"""Native collaboration fixtures shared by the HTTP and two-browser tests."""

import json
from unittest.mock import patch

from test_plan_proposals import event, plan, turn
from test_sessions import T, metadata


def native_mode(mode):
    return {
        "mode": mode,
        "settings": {"model": "fixture", "reasoning_effort": "high", "developer_instructions": None},
    }


def native_settings(mode):
    return {"model": "fixture", "effort": "high", "collaborationMode": native_mode(mode)}


def native_goal(**changes):
    return {
        "threadId": T,
        "objective": "Verify completion criteria",
        "status": "active",
        "updatedAt": 10,
        "createdAt": 10,
        "tokensUsed": 0,
        "timeUsedSeconds": 0,
        **changes,
    }


class PlanWire:
    def __init__(self, wire):
        self.wire = wire
        self.fallback = wire.send
        self.wire.goal = None
        self.failure = None
        self.omit_notice = False
        self.mode = "default"
        self.mode_masks = ["default", "plan"]
        self.native_thread = dict(metadata(), name=wire.name, model="fixture", reasoningEffort="high")

    async def send(self, raw):
        """Extend the isolated wire, retaining the actual RPC reader and before-send checks."""
        msg = json.loads(raw)
        method = msg.get("method")
        params = msg.get("params", {})
        if method != "collaborationMode/list" and params.get("threadId") != T:
            return await self.fallback(raw)
        if method == "thread/resume":
            result = {
                "thread": self.native_thread,
                "model": "fixture",
                "reasoningEffort": "high",
                "collaborationMode": native_mode(self.mode),
                "initialTurnsPage": {"data": [turn("old", plan("Initial proposal"))]},
            }
        elif method == "thread/read":
            result = {"thread": self.native_thread}
        elif method == "collaborationMode/list":
            result = {"data": [{"mode": mode} for mode in self.mode_masks]}
        elif method == "thread/settings/update" and "collaborationMode" in params:
            result = {}
            if not self.omit_notice and self.failure != method:
                self.mode = params["collaborationMode"]["mode"]
                settings = native_settings(self.mode)
                await self.wire.q.put(json.dumps(event("thread/settings/updated", threadSettings=settings)))
        elif method == "thread/goal/set" and "objective" in params:
            if self.failure != method:
                self.wire.goal = native_goal(
                    objective=params["objective"], status=params.get("status", "active")
                )
                await self.wire.q.put(json.dumps(event("thread/goal/updated", goal=self.wire.goal)))
            result = {"goal": self.wire.goal}
        else:
            return await self.fallback(raw)
        self.wire.calls.append((method, params))
        response = (
            {"error": {"code": -32000, "message": "fixture rejected"}}
            if self.failure == method
            else {"result": result}
        )
        await self.wire.q.put(json.dumps({"id": msg["id"], **response}))


def install_plan_wire(case, wire):
    native = PlanWire(wire)
    case.enterContext(patch.object(wire, "send", native.send))
    return native
