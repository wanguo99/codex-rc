"""Last observed tmux metadata, isolated from the interactive byte stream."""

import asyncio
from time import time_ns

import asyncssh
from fastapi import HTTPException

from ..domain import Conflict
from ..rpc import RpcError
from ..schemas import TerminalSlot
from .terminal_mux import Managed, Refused, discover


def timestamp():
    # Order concurrent probes by their start, not their completion.
    return time_ns() // 1_000_000


async def project_terminals(connections, entry, rows, *, snapshot):
    """Only enrich rows already authorized by the catalog. Never open SSH here."""
    if not rows or entry.terminal_restricted or entry.windows:
        return
    store = connections.thread_store
    ids = [row["id"] for row in rows]
    try:
        scope = store.scope(entry)
        if not snapshot and await store.has_terminals(scope, ids):
            # A cold ordinary page can use the same account cache as the rest of
            # the authorized catalog. An active-threads snapshot may not issue RPCs.
            async with asyncio.timeout(3):
                account = await entry.usage.account_identity(allow_accountless=True)
            if not account:
                return
            scope = store.scope(entry)
            if entry.usage.observed_account_scope() != (
                ":".join(account) if isinstance(account, tuple) else None
            ):
                return
        records = await store.load_terminals(scope, ids)
        if scope != store.scope(entry):
            return
        for row in rows:
            slots = records.get(row["id"])
            if slots:
                row["terminalSlots"] = [TerminalSlot.model_validate(item) for item in slots]
    except HTTPException as exc:
        if exc.status_code != 503:
            raise
    except (Conflict, RpcError, TimeoutError, ConnectionError, ValueError):
        # Unavailable auxiliary metadata must not discard a usable thread list.
        return


async def foreground(managed, ssh):
    try:
        return await managed.status(ssh)
    except (asyncssh.Error, TimeoutError, OSError, Refused, ValueError):
        return "unknown"


class TerminalInventory:
    """Stores only slot identity, foreground state and the last observation time."""

    def __init__(self, store, entry, thread, space, ssh, check, native_identity, account):
        self.store = store
        self.entry = entry
        self.scope = store.scope(entry)
        self.thread = thread
        self.space = space
        self.ssh = ssh
        self.check = check
        self.native_identity = native_identity
        self.account = account

    def verify(self):
        self.check()
        if self.scope != self.store.scope(self.entry):
            raise Refused("changed")

    async def record(self, managed, state, at, *, discovered=False):
        self.verify()
        try:
            # Only a fresh discovery can replace a different instance. The
            # second CAS can fill a missing row after temporary storage failure.
            for expected in (...,) if discovered else (managed.instance, None):
                accepted = await self.store.save_terminal(
                    self.scope,
                    self.thread,
                    managed.slot,
                    managed.instance,
                    state,
                    at,
                    expected_instance=expected,
                )
                if accepted:
                    break
                self.verify()
        except HTTPException as exc:
            if exc.status_code != 503:
                raise
            # A busy auxiliary database must never disconnect a healthy PTY.
            accepted = None
        self.verify()
        return accepted

    async def remembered(self):
        self.verify()
        try:
            items = (await self.store.load_terminals(self.scope, [self.thread])).get(self.thread, [])
        except HTTPException as exc:
            if exc.status_code != 503:
                raise
            items = []
        self.verify()
        return {item["slot"]: item for item in items}

    async def scan(self, *, known=None):
        """Explicit refresh, or the initial discovery on an already opened terminal."""
        self.verify()
        if known is None:
            at = timestamp()
            slots = await discover(self.ssh, self.space)
            if slots is None:
                raise Refused("probe")
        else:
            slots, at = known
        old = await self.remembered()
        active = [Managed(f"{self.space}-{slot}", slot, instance, True) for slot, instance in slots.items()]
        states = await asyncio.gather(*(foreground(term, self.ssh) for term in active))
        self.verify()
        result = {}
        superseded = False
        for term, state in zip(active, states, strict=True):
            prior = old.get(term.slot)
            if state == "unknown" and prior and prior["instance"] == term.instance:
                # A failed foreground probe cannot advance the last confirmation.
                result[term.slot] = (
                    prior
                    if prior["state"] == "ended" or prior["confirmedAt"] > at
                    else dict(prior, state="unknown")
                )
                continue
            accepted = await self.record(term, state, at, discovered=True)
            if accepted is False:
                superseded = True
                continue
            result[term.slot] = dict(slot=term.slot, instance=term.instance, state=state, confirmedAt=at)
        for slot, last in old.items():
            if slot in slots:
                continue
            if last["state"] != "ended" and last["confirmedAt"] <= at:
                term = Managed(f"{self.space}-{slot}", slot, last["instance"], True)
                if await self.record(term, "ended", at) is False:
                    superseded = True
                    continue
                last = dict(last, state="ended", confirmedAt=at)
            result[slot] = last
        if superseded:
            # A second device already observed a replacement or a newer status.
            # Never re-display the stale instance even to the slower inspector.
            result.update(await self.remembered())
        self.verify()
        return [result[slot] for slot in sorted(result)]

    async def refresh(self):
        """An attached pane may explicitly request a fresh, authorized inventory."""
        self.verify()
        try:
            async with asyncio.timeout(12):
                if await self.native_identity() != self.account:
                    raise Refused("changed")
                return await self.scan()
        except (asyncssh.Error, TimeoutError, OSError, ValueError, RpcError):
            return None
        except Refused as exc:
            if exc.args != ("probe",):
                raise
            return None

    async def observe(self, managed, initial, inspect, send):
        """A single reader serializes probes, independently of PTY input and output."""
        slots = await self.scan(known=initial)
        current = next((s for s in slots if s["instance"] == managed.instance), None)
        last = current["state"] if current else "unknown"
        saved_at = current["confirmedAt"] if current else 0
        await send(dict(type="status", state=last, slots=slots))
        while True:
            try:
                await asyncio.wait_for(inspect.wait(), 8 if last == "unknown" else 4)
            except TimeoutError:
                self.verify()
                at = timestamp()
                status = await foreground(managed, self.ssh)
                self.verify()
                if last == status and (status == "unknown" or at - saved_at < 60_000):
                    continue
                if status != "unknown":
                    if await self.record(managed, status, at) is False:
                        # A slow observation cannot update a replacement in the same slot.
                        continue
                    saved_at = at
                await send(dict(type="status", state=status, confirmedAt=saved_at))
                last = status
            else:
                # Clear the signal before sending the reply. The next explicit tap
                # can then queue one additional read while the cooldown is active.
                slots = await self.refresh()
                inspect.clear()
                current = next((s for s in slots or [] if s["instance"] == managed.instance), None)
                if current:
                    # Measure the next change against the state the user just
                    # saw, even for a short task between two regular polls.
                    last, saved_at = current["state"], current["confirmedAt"]
                await send(dict(type="inventory", slots=slots))
                await asyncio.sleep(1)
