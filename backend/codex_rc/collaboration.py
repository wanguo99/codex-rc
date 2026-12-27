"""Verified native collaboration settings. Never retain developer instructions."""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from uuid import uuid4

if TYPE_CHECKING:
    from .domain import ThreadState
    from .sessions import SessionManager


# Codex rust-v0.180.0, codex-rs/collaboration-mode-templates/templates/{mode}.md.
# Native settings expand null into these templates after a mode change. A
# different, non-null value might be a custom instruction and must survive.
_TEMPLATES = {
    "default": "1042cc643eb0147ca1039b19287c7462ceb297502f7f310d9664ac323a12feca",
    "plan": "d6d46c2d460a9d91ada2167605a8dfc56efde6b2ab61e101444c736c6fd6960a",
}


def _builtin(mode: str, instructions) -> bool:
    return instructions is None or (
        isinstance(instructions, str)
        and len(instructions) <= 16_384
        and hashlib.sha256(instructions.encode("utf-8", "surrogatepass")).hexdigest() == _TEMPLATES[mode]
    )


def _valid_settings(model, effort) -> bool:
    return (
        isinstance(model, str)
        and 0 < len(model) <= 256
        and model.strip() == model
        and (effort is None or (isinstance(effort, str) and 0 < len(effort) <= 128))
    )


@dataclass(slots=True)
class Collaboration:
    mode: str | None = None
    revision: str | None = None
    switched_from: str | None = None
    model: str | None = None
    effort: str | None = None
    activity_seq: int = 0
    # A goal notice rotates revision too. Distinguish that expected change
    # from a same-mode settings write by another client during activation.
    settings_seq: int = field(default=0, init=False)
    notification: asyncio.Future[str | None] | None = field(default=None, repr=False, compare=False)

    def invalidate(self, *, keep_mode: bool = False) -> None:
        if not keep_mode:
            self.mode = None
        self.model = self.effort = self.revision = self.switched_from = None

    def activity(self) -> None:
        """A different turn or goal can start and finish between two control reads."""
        self.activity_seq += 1
        self.switched_from = None
        if self.notification is not None and not self.notification.done():
            # An intervening operation preceded our mode confirmation. Still
            # project a later native notice, but don't authorize a follow-up.
            self.notification.set_result(None)
            self.revision = None
        elif self.revision and (self.mode == "default" or self.notification is not None):
            # Default can authorize starting a goal directly. Discussion
            # turns in Plan have separate, content-based proposal revisions.
            self.revision = uuid4().hex

    def created(self, result: dict) -> None:
        """Only a successful RC thread/start can seed an explicit first Plan selection."""
        if "collaborationMode" in result:
            self.observe(result, resumed=True)
            return
        model, effort = result.get("model"), result.get("reasoningEffort")
        if "reasoningEffort" in result and _valid_settings(model, effort):
            self.model, self.effort = model, effort
            self.revision = uuid4().hex

    def observe(self, settings: dict, *, resumed: bool = False) -> None:
        """Project a resume response or a complete settings notification."""
        self.settings_seq += 1
        native = settings.get("collaborationMode")
        raw_mode = native.get("mode") if isinstance(native, dict) else None
        mode = raw_mode if raw_mode in ("default", "plan") else None
        params = native.get("settings") if mode else None
        model = settings.get("model")
        effort = settings.get("reasoningEffort" if resumed else "effort")
        valid = (
            mode is not None
            and isinstance(params, dict)
            # The native RPC replaces this object. Never silently discard
            # fields introduced by a different protocol or template dialect.
            and native.keys() == {"mode", "settings"}
            and params.keys() <= {"model", "reasoning_effort", "developer_instructions"}
            and _valid_settings(model, effort)
            and params.get("model") == model
            and params.get("reasoning_effort") == effort
            and _builtin(mode, params.get("developer_instructions"))
        )
        if valid:
            # The transport already discards duplicate sequences. A distinct
            # notification can also represent permission or service-tier edits.
            self.revision = uuid4().hex
            self.model, self.effort = model, effort
            self.switched_from = None
        else:
            self.invalidate()
        self.mode = mode
        if not resumed and self.notification is not None and not self.notification.done():
            self.notification.set_result(self.revision)

    def matches(self, settings: dict) -> bool:
        return self.model == settings.get("model") and self.effort == settings.get("effort")

    def verified_revision(self, state: ThreadState) -> str | None:
        if state.attached and state.stale_until is None and self.matches(state.settings):
            return self.revision
        return None


def require_idle(state: ThreadState) -> None:
    """Synchronous guard used under the thread lock and at actual dispatch."""
    from .domain import Conflict

    facts = state.facts()
    if (
        facts.status != "idle"
        or not facts.direct_input_ready
        or facts.local_activity
        or state.buffer is not None
    ):
        raise Conflict("请等待会话空闲并完成待处理交互。")


def require_mode(state: ThreadState, mode: str | None, expected_revision: str) -> None:
    from .domain import Conflict

    require_idle(state)
    if (
        not expected_revision
        or state.collaboration.mode != mode
        or state.collaboration.verified_revision(state) != expected_revision
    ):
        raise Conflict("会话模式或模型设置已变化，请刷新核对。")


async def read_idle_thread(m: SessionManager, state: ThreadState) -> dict:
    """Verify current native thread metadata without waking or rejoining it."""
    from .domain import Conflict, ThreadFacts
    from .session_scan import read_thread

    rpc, epoch = m.ensure_connected(), m.epoch
    ident = state.id
    if not m.synchronized or m.require(ident) is not state:
        raise Conflict("会话设置待核对。")
    latest = read_thread(await rpc.call("thread/read", {"threadId": ident, "includeTurns": False}), ident)
    facts = ThreadFacts.observe(latest)
    if (
        m.epoch != epoch
        or m.rpc is not rpc
        or not m.connected
        or not m.synchronized
        or m.require(ident) is not state
        or not m.eligible(latest)
        or latest.get("ephemeral")
        or facts.status != "idle"
        or facts.flags
        or not facts.can_accept_direct_input
    ):
        raise Conflict("会话状态或模型已变化，请刷新核对。")
    return latest


async def verify_native_idle(m: SessionManager, state: ThreadState) -> None:
    from .domain import Conflict

    revision = state.collaboration.verified_revision(state)
    if not revision:
        raise Conflict("会话设置待核对。")
    latest = await read_idle_thread(m, state)
    if (
        state.collaboration.verified_revision(state) != revision
        or latest.get("model") != state.collaboration.model
        or "reasoningEffort" not in latest
        or latest["reasoningEffort"] != state.collaboration.effort
    ):
        raise Conflict("会话状态或模型已变化，请刷新核对。")
