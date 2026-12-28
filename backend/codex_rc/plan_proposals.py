"""Bounded per-thread projection of native Plan items, distinct from execution steps."""

from __future__ import annotations

import hashlib
import json

MAX_STEPS = 500
MAX_STEP_LENGTH = 4096
MAX_PLAN_LENGTH = 200_000


def checklist_issue(steps: object) -> str | None:
    """Reject the full update without echoing any native text into a diagnostic."""
    if not isinstance(steps, list) or not steps:
        return "没有收到有效的阶段列表。"
    if len(steps) > MAX_STEPS:
        return f"清单超过 {MAX_STEPS} 个阶段，请合并相近阶段。"
    total = 0
    for index, row in enumerate(steps, 1):
        text = row.get("step") if isinstance(row, dict) else None
        if not isinstance(text, str) or not text.strip() or "\x00" in text:
            return f"阶段 {index} 缺少有效内容。"
        if len(text) > MAX_STEP_LENGTH:
            return f"阶段 {index} 超过 {MAX_STEP_LENGTH} 个字符，请缩短说明。"
        if row.get("status") not in ("pending", "inProgress", "completed"):
            return f"阶段 {index} 的状态无效。"
        total += len(text)
        if total > MAX_PLAN_LENGTH:
            return f"阶段说明合计超过 {MAX_PLAN_LENGTH} 个字符，请精简清单。"
    return None


def _digest(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def _identifier(value) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 128 and value.strip() == value and value.isprintable()


def _last_plan(turn: dict) -> dict | None:
    if turn.get("itemsView") == "summary":
        return None
    return next((item for item in reversed(turn.get("items", [])) if item.get("type") == "plan"), None)


class PlanProposals:
    """Only completed native items can become a proposal. Deltas stay in the turn cache."""

    def __init__(self, thread_id: str, limit: int) -> None:
        self.thread_id = thread_id
        self.limit = limit
        self._accepted: dict | None = None
        self._live: dict | None = None
        self._pending: tuple[str, str] | None = None
        self._adopted: dict | None = None
        self._goal_key: str | None = None
        self._notified_goal: str | None = None
        self._steps_revision: str | None = None
        self.plan_revision: str | None = None
        self._next_history_page: str | None = None

    @property
    def proposal(self) -> dict | None:
        return self._live or self._accepted

    @property
    def adopted(self) -> dict | None:
        return self._adopted

    @property
    def pending(self) -> bool:
        return self._pending is not None

    @property
    def revision(self) -> str | None:
        return self.proposal["revision"] if self.proposal and not self.pending else None

    def _refresh(self) -> None:
        # Include previews so a truncated item also invalidates an open panel.
        self.plan_revision = (
            _digest(self._steps_revision, self.proposal, self._adopted and self._adopted["revision"])
            if self.proposal or self._adopted
            else self._steps_revision
        )

    def steps_changed(self, current: dict | None, last: dict | None) -> None:
        self._steps_revision = _digest(current, last) if current or last else None
        self._refresh()

    def _snapshot(self, turn: str, item: dict) -> dict | None:
        text = item.get("text")
        if (
            item.get("type") != "plan"
            or item.get("status") not in (None, "completed")
            or not _identifier(turn)
            or not _identifier(item.get("id"))
            or not isinstance(text, str)
        ):
            return None
        preview = text[: self.limit]
        if not preview.strip() or "\x00" in preview:
            return None
        truncated = bool(len(text) > self.limit or item.get("truncated") or item.get("truncatedText"))
        return {
            "turnId": turn,
            "itemId": item["id"],
            "text": preview,
            "truncated": truncated,
            "revision": None if truncated else _digest(self.thread_id, preview),
        }

    def start(self, turn: str, item: str) -> None:
        if not _identifier(turn) or not _identifier(item):
            return
        if self._live and (self._live["turnId"], self._live["itemId"]) == (turn, item):
            return
        self._pending = (turn, item)

    def complete(self, turn: str, item: dict, *, repeated: bool) -> None:
        if self._pending and self._pending != (turn, item.get("id")):
            return
        if repeated and self._live and self._live["itemId"] != item.get("id"):
            return
        snapshot = self._snapshot(turn, item)
        if snapshot is not None:
            self._pending = None
            self._live = snapshot
            self._refresh()

    def observe_turn(self, turn: dict) -> None:
        ident = turn["id"]
        status = turn.get("status")
        if status == "inProgress":
            if self._pending and self._pending[0] != ident:
                self._pending = None
            if self._live and self._live["turnId"] != ident:
                # The completed item remains authoritative if the terminal
                # event was missed. Only an explicit failure cancels it.
                self._accepted = self._live
                self._live = None
            if item := _last_plan(turn):
                self.start(ident, item.get("id"))
            return
        if status not in ("completed", "failed", "interrupted"):
            return
        if self._pending and self._pending[0] == ident:
            self._pending = None
        live = self._live and self._live["turnId"] == ident
        if status == "completed":
            # A terminal snapshot may omit items. Never infer a final item from
            # the locally concatenated deltas, including on successful turns.
            if live:
                self._accepted = self._live
            elif item := _last_plan(turn):
                self._accepted = self._snapshot(ident, item) or self._accepted
                self._refresh()
        if live:
            self._live = None
            if status != "completed":
                self._refresh()

    def restore(self, turn: str, item: dict) -> bool:
        """Fill a missing snapshot only. History can arrive after newer live notifications."""
        if self.proposal is not None or (self._pending and self._pending[0] == turn):
            return False
        self._accepted = self._snapshot(turn, item)
        if not self._accepted:
            return False
        self._refresh()
        return True

    def hydrate(self, turns: list[dict]) -> None:
        if self.proposal:
            return
        for turn in turns:  # Newest turn first, chronological items inside each turn.
            # A summary can omit a newer plan or contain a shortened preview.
            # A user-initiated full item page can later fill this gap.
            if turn.get("itemsView") == "summary" or turn.get("truncatedItems"):
                return
            item = _last_plan(turn)
            if item and turn.get("status") == "inProgress" and not self.pending:
                self.start(turn.get("id"), item.get("id"))
            if item and turn.get("status") == "completed":
                self.restore(turn.get("id"), item)
                return

    def history_page(
        self, cursor: str | None, next_cursor: str | None, candidate: tuple[str, dict] | None
    ) -> bool:
        # A valid old cursor alone cannot prove that no newer plan was skipped.
        # Follow only a continuous, validated chain beginning at the head.
        if self.proposal or (cursor is not None and self._next_history_page != _digest(cursor)):
            return False
        self._next_history_page = _digest(next_cursor) if next_cursor and not candidate else None
        return bool(candidate and self.restore(*candidate))

    def _goal_identity(self, goal: dict | None) -> str | None:
        # The native goal has no separate ID. Counters, status and token budget
        # may change while the same objective is executing.
        if (
            not isinstance(goal, dict)
            or goal.get("threadId") != self.thread_id
            or type(goal.get("createdAt")) is not int
            or not isinstance(goal.get("objective"), str)
            or not goal["objective"].strip()
        ):
            return None
        return _digest(self.thread_id, goal["createdAt"], goal["objective"])

    def bind_goal(self, proposal: dict | None, goal: dict | None) -> None:
        self._goal_key = (
            self._goal_identity(goal)
            if proposal and proposal.get("revision") and not proposal.get("truncated")
            else None
        )
        self._adopted = proposal.copy() if self._goal_key else None
        self._refresh()

    def observe_goal(self, goal: dict | None) -> None:
        self._notified_goal = self._goal_identity(goal)
        if self._adopted and self._goal_key != self._notified_goal:
            self.bind_goal(None, None)

    def matches_notice(self, goal: dict | None) -> bool:
        return self._notified_goal is not None and self._notified_goal == self._goal_identity(goal)

    def for_goal(self, goal: dict | None) -> dict | None:
        """Reconcile only a newly verified goal read or native notification."""
        if self._adopted and self._goal_key != self._goal_identity(goal):
            self.bind_goal(None, None)
        return self._adopted
