"""Isolated browser delivery, lost reply and interrupt against one simulated account.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/delivery_pair.py
Repeat with --narrow or --rust-binary PATH embedding exactly the local frontend/dist.
"""

from uuid import UUID

from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED, TURN
from single_target import run_single

BEFORE = "earlier"
FIRST = "paired ordinary"
LOST = "paired lost reply"


class Delivery(Target):
    """Only a synthetic event stream. No commands, shell, or real session."""

    def __init__(self, home):
        super().__init__(home, "alpha")
        self.running = False
        self.items = []
        self.failed = False

    async def rpc(self, ws, method, params):
        # A WebSocket handler error can close a stream without exiting the test.
        try:
            return await self.reply(ws, method, params)
        except Exception:
            self.failed = True
            raise AssertionError("Synthetic delivery fixture rejected a frame") from None

    async def reply(self, ws, method, params):
        if method == "thread/turns/list":
            rows = [{"id": BEFORE, "status": "completed", "items": [], "itemsView": "notLoaded"}]
            if self.items:
                status = "inProgress" if self.running else "interrupted"
                rows.insert(0, {"id": TURN, "status": status, "items": [], "itemsView": "notLoaded"})
            return {"data": rows[: params.get("limit", len(rows))]}
        if method == "thread/items/list":
            rows = [{"turnId": TURN, "item": row} for row in reversed(self.items)]
            rows.append(
                {"turnId": BEFORE, "item": {"type": "agentMessage", "id": "answer", "text": self.text}}
            )
            return {"data": rows[: params.get("limit", len(rows))]}
        if method in {"turn/start", "turn/steer"}:
            initial = method == "turn/start"
            turn = {"id": TURN, "status": "inProgress", "items": []}
            if initial:
                self.running = True
                await self.emit("turn/started", turn=turn)
            item = {
                "id": "submitted-" + str(len(self.items) + 1),
                "type": "userMessage",
                "content": params["input"],
                "clientId": params["clientUserMessageId"],
            }
            self.items.append(item)
            await self.emit("item/completed", turnId=TURN, item=item)
            return {"turn": turn} if initial else {"turnId": TURN}
        if method == "turn/interrupt":
            self.running = False
            await self.emit("turn/completed", turn={"id": TURN, "status": "interrupted"})
            return {}
        return await super().rpc(ws, method, params)

    def verify(self, mode):
        expected = [("turn/start", FIRST), ("turn/steer", LOST)]
        if mode == "python":
            expected.append(("turn/interrupt", None))
        self.verify_delivery(expected, running=mode == "rust")

    def verify_delivery(self, expected, *, running):
        assert self.auth and self.paths and set(self.paths) == {self.expected_path}
        assert not self.failed and not self.responses and not self.unexpected
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert all(p.get("threadId") == ACTIVE for p in self.calls("thread/resume"))
        reads = {
            "initialize",
            "initialized",
            "account/read",
            "account/rateLimits/read",
            "thread/loaded/list",
            "thread/list",
            "thread/read",
            "thread/resume",
            "thread/turns/list",
            "thread/items/list",
        }
        assert {f.get("method") for f in self.frames} <= reads | {action for action, _ in expected}
        writes = [(f["method"], f["params"]) for f in self.frames if f.get("method", "").startswith("turn/")]
        assert len(writes) == len(expected)
        ids = set()
        for (method, fields), (action, text) in zip(writes, expected, strict=True):
            assert method == action
            params = {"threadId": ACTIVE}
            if text is None:
                params["turnId"] = TURN
            else:
                operation = fields["clientUserMessageId"]
                assert str(UUID(operation)) == operation and operation not in ids
                ids.add(operation)
                params.update(input=[{"type": "text", "text": text}], clientUserMessageId=operation)
                if action == "turn/steer":
                    params["expectedTurnId"] = TURN
            assert fields == params
        assert self.running is running


if __name__ == "__main__":
    run_single(Delivery, "delivery_pair.mjs", __doc__)
