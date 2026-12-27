"""Atomic, account-scoped manual ordering across one owner's connected targets."""

from __future__ import annotations

import asyncio
import hmac
from typing import Annotated

from fastapi import HTTPException
from pydantic import Field, StrictBool, model_validator

from ..domain import Conflict, StaleScope
from ..session_scan import catalog_page
from .personal import personal_busy, personal_db
from .schemas import StrictBody
from .thread_preferences import MAX_MANUAL_ORDER, MAX_MANUAL_RANK, ThreadId


class SessionOrderTarget(StrictBody):
    targetId: str = Field(min_length=1, max_length=128)
    connectionEpoch: str = Field(min_length=1, max_length=128)
    scope: str = Field(pattern=r"^[0-9a-f]{64}$")
    revision: int = Field(strict=True, ge=0)
    positions: dict[ThreadId, Annotated[int, Field(strict=True, ge=0, lt=MAX_MANUAL_ORDER)]] = Field(
        min_length=1,
        max_length=MAX_MANUAL_ORDER,
        description="This target's thread IDs mapped to indices in the combined visible order.",
    )


class SessionOrderWrite(StrictBody):
    pinned: StrictBool
    targets: list[SessionOrderTarget] = Field(
        min_length=1,
        max_length=128,
        description="One entry per target. Together the positions must be exactly 0 through N-1 (2–2000 rows).",
    )

    @model_validator(mode="after")
    def check_positions(self):
        if len({item.targetId for item in self.targets}) != len(self.targets):
            raise ValueError("Duplicate target")
        positions = [n for item in self.targets for n in item.positions.values()]
        if not 2 <= len(positions) <= MAX_MANUAL_ORDER or sorted(positions) != list(range(len(positions))):
            raise ValueError("Expected one contiguous permutation")
        return self


def _check_tier(data, item, pinned):
    pins = set(data.pins)
    if any((ident in pins) != pinned for ident in item.positions):
        raise Conflict("会话置顶状态已变化，请刷新。")
    if (
        len(data.manualRanks.keys() | item.positions.keys()) > MAX_MANUAL_ORDER
        or len(set(data.manualOrder) | item.positions.keys()) > MAX_MANUAL_ORDER
    ):
        raise Conflict("已超出会话手动排序上限。")


def _assign_slots(db, owner, targets, records):
    """Permute selected slots only. A hidden, offline or different-tier row keeps its rank."""
    slots = set()
    count = 0
    for item, data in zip(targets, records, strict=True):
        count += len(item.positions)
        slots.update(data.manualRanks[ident] for ident in item.positions if ident in data.manualRanks)
    ranks = sorted(slots)
    if count > len(ranks):
        # Under the same BEGIN IMMEDIATE as the revision checks and inserts.
        # Include disconnected targets, without returning any of their IDs.
        start = db.execute(
            """SELECT COALESCE(MAX(r.value), -1) + 1
               FROM central_preferences p, json_each(
                   CASE WHEN json_valid(p.data) THEN p.data ELSE '{}' END, '$.manualRanks'
               ) r WHERE p.workspace_id=? AND p.user_id=? AND r.type='integer'""",
            (owner.workspace_id, owner.user_id),
        ).fetchone()[0]
        end = start + count - len(ranks)
        if end - 1 > MAX_MANUAL_RANK:
            raise Conflict("已超出会话手动排序上限。")
        ranks.extend(range(start, end))
    for item, data in zip(targets, records, strict=True):
        data.manualRanks.update({ident: ranks[index] for ident, index in item.positions.items()})
        # Older clients still consume the per-target list. Preserve hidden slots
        # here too, appending new slots only after those already in that list.
        ordered = iter(sorted(item.positions, key=item.positions.__getitem__))
        data.manualOrder = [
            next(ordered) if ident in item.positions else ident for ident in dict.fromkeys(data.manualOrder)
        ]
        data.manualOrder.extend(ordered)


def _check_connection(service, owner, item, entry, sequence):
    service.check(owner, item.targetId, entry, item.connectionEpoch)
    if entry.manager.allowlist:
        raise Conflict("受限会话范围内不覆盖账户共享偏好。")
    service.check_removals(entry.manager, item.positions, sequence)


async def _check_account(service, owner, item, entry, sequence):
    # Another target's read or waiting for admission can outlive this grant.
    _check_connection(service, owner, item, entry, sequence)
    identity = await entry.usage.account_identity(fresh=True)
    _check_connection(service, owner, item, entry, sequence)
    scope = service.scope_key(owner, item.targetId, ":".join(identity) if identity else None)
    if not scope or not hmac.compare_digest(scope, item.scope):
        raise StaleScope("账户作用域已变化。")


async def _validate_rows(service, owner, item, entry, sequence):
    manager = entry.manager
    # Newly created, still unmaterialized threads may not appear in thread/list.
    # Other saved references (including previously ranked ones) can now be archived.
    ids = [ident for ident in item.positions if not manager.current_created(ident)]
    for start in range(0, len(ids), 100):
        batch = ids[start : start + 100]
        params = manager.saved_params()
        params.update(includedThreadIds=batch, limit=100, useStateDbOnly=True)
        rows, _ = catalog_page(await entry.rpc.call("thread/list", params))
        _check_connection(service, owner, item, entry, sequence)
        valid = {row["id"] for row in rows if manager.eligible(row) and not row.get("ephemeral")}
        if not valid.issuperset(batch):
            raise Conflict("部分会话不在当前账户的授权目录中。")


def _commit(service, owner, body, checks):
    for item, entry, sequence in checks:
        _check_connection(service, owner, item, entry, sequence)
        scope = service.scope_key(owner, item.targetId, entry.usage.observed_account_scope())
        if not scope or not hmac.compare_digest(scope, item.scope):
            raise StaleScope("账户作用域已变化。")
    with service.repo.db(write=True) as db:
        service.registry.require_active(db, owner)
        records = []
        with personal_db(service.repo.path, timeout=0) as personal:
            for item in body.targets:
                data = service.checked_preferences(db, owner, item.targetId, item.scope, item.revision)
                _check_tier(data, item, body.pinned)
                service.check_deleted(personal, item.targetId, item.scope, item.positions.keys())
                records.append(data)
        _assign_slots(db, owner, body.targets, records)
        for item, data in zip(body.targets, records, strict=True):
            service.store(db, owner, item.targetId, item.scope, item.revision, data)
    return records


async def write_session_order(service, owner, body, slots):
    # Authorize every target before doing native reads. Never start a connection,
    # hold one target's admission slot while waiting for another, or write a turn.
    checks = []
    for item in body.targets:
        entry = service.connections.reader(owner, item.targetId)
        if item.connectionEpoch != entry.manager.epoch:
            raise StaleScope("环境连接已变化。")
        if entry.manager.allowlist:
            raise Conflict("受限会话范围内不覆盖账户共享偏好。")
        checks.append((item, entry, entry.manager.last_seq))

    for item, entry, sequence in checks:
        async with slots.acquire(owner.user_id, item.targetId, readonly=False):
            _check_connection(service, owner, item, entry, sequence)
            scope = await service.scope(owner, item.targetId, entry, item.connectionEpoch)
            if not scope or not hmac.compare_digest(scope, item.scope):
                raise StaleScope("账户作用域已变化。")
            with service.repo.db() as db:
                data = service.checked_preferences(db, owner, item.targetId, item.scope, item.revision)
                _check_tier(data, item, body.pinned)
            await _validate_rows(service, owner, item, entry, sequence)

    # Only retry an uncommitted storage check. Never repeat membership reads
    # after a personal-store lock or issue a second write after a commit.
    for delay in (0.025, 0.05, None):
        for item, entry, sequence in checks:
            async with slots.acquire(owner.user_id, item.targetId, readonly=False):
                await _check_account(service, owner, item, entry, sequence)
        try:
            records = _commit(service, owner, body, checks)
            break
        except HTTPException as exc:
            if delay is None or not personal_busy(exc):
                raise
            await asyncio.sleep(delay)

    result = []
    for (item, entry, _), data in zip(checks, records, strict=True):
        entry.manager.preferences_revision += 1
        entry.manager.changed()
        result.append(service.view(item.targetId, item.connectionEpoch, item.scope, item.revision + 1, data))
    return result
