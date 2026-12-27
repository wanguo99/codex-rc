"""Reconcile native goal counters without retaining the objective or estimating tokens."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass


def goal_revision(goal: dict) -> str:
    # Native updatedAt has second precision. Bind edits to the observed goal,
    # excluding counters that may advance without changing the user's intent.
    fields = ("threadId", "createdAt", "objective", "status", "tokenBudget")
    payload = json.dumps([goal.get(key) for key in fields], separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class GoalUsage:
    revision: str
    updated: int
    tokens: int
    seconds: int

    @classmethod
    def read(cls, thread: str, goal: dict | None) -> GoalUsage | None:
        if (
            not isinstance(goal, dict)
            or goal.get("threadId") != thread
            or not isinstance(goal.get("objective"), str)
            or not goal["objective"].strip()
            or not isinstance(goal.get("status"), str)
        ):
            return None
        fields = ("createdAt", "updatedAt", "tokensUsed", "timeUsedSeconds")
        if any(type(goal.get(k)) is not int or goal[k] < 0 for k in fields):
            return None
        return cls(goal_revision(goal), goal["updatedAt"], goal["tokensUsed"], goal["timeUsedSeconds"])

    def advances(self, current: GoalUsage | None) -> bool:
        # Keep both values from one report. Never combine maxima from two
        # snapshots or use the cumulative usage of the entire thread.
        return (
            current is not None
            and self.revision == current.revision
            and self.updated >= current.updated
            and self.tokens >= current.tokens
            and self.seconds >= current.seconds
            and (self.tokens > current.tokens or self.seconds > current.seconds)
        )
