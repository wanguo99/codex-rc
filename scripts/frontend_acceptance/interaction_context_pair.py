"""Inspect approval contexts in two browsers. No decision or native write is permitted."""

from unittest.mock import patch

from interaction_approvals_pair import FAMILIES, decision
from interaction_pair import READS, InteractionTarget
from rust_fixture import ACTIVE, TURN
from single_target import run_single


def entry(path, access="read"):
    return {"fileSystem": {"entries": [{"access": access, "path": path}]}}


# Display-only synthetic scopes. Neither the fixture nor the browser receives
# permission to execute the requested action or access any of these paths.
VARIANTS = {
    "large": {"command": "L" * 9100, "reason": "row\n" * 2300},
    "grant-root": {"grantRoot": "/"},
    "read-list": {"additionalPermissions": {"fileSystem": {"read": ["/etc"]}}},
    "write-list": {"additionalPermissions": {"fileSystem": {"write": ["/var"]}}},
    "listed": {"additionalPermissions": entry({"type": "path", "path": "/usr"})},
    "pattern": {"additionalPermissions": entry({"type": "glob_pattern", "pattern": "/**"}, "write")},
    "root-kind": {"additionalPermissions": entry({"type": "special", "value": {"kind": "root"}})},
    "extra": {"additionalPermissions": {"network": {"enabled": True}}},
    "grant": {"grantRoot": "/synthetic/sample"},
    "nulls": {"additionalPermissions": None},
    "empty": {"additionalPermissions": {"fileSystem": {}, "network": None}},
    "other-access": {"additionalPermissions": entry({"type": "path", "path": "/"}, "none")},
    "other-kind": {"additionalPermissions": entry({"type": "special", "value": {"kind": "project"}})},
    "only-cancel": {"availableDecisions": ["cancel"]},
    "only-decline": {"availableDecisions": ["decline"]},
    "missing": {"command": None},
    "unknown": {"kind": "unknown"},
    "file-missing": {},
    "oversize": {"command": "M" * (266 * 1024)},
}
ITEMS = (*FAMILIES, *VARIANTS)
STEPS = ("ready", *(step for name in ITEMS for step in (name, "cancel")), "final")


def sample(name):
    family = name if name in FAMILIES else "file" if name == "file-missing" else "command"
    frame = decision(family, (name, "expanded", "decline", "pointer"))
    if name == "command":
        frame["params"].update(
            command="Synthetic /etc    display", reason="Panel  detail", environmentId="fixture-env"
        )
    frame["params"].update(VARIANTS.get(name, {}))
    return frame


class ContextTarget(InteractionTarget):
    async def rpc(self, ws, method, params):
        if method == "thread/items/read":
            # Only the synthetic missing diff can be recovered, and it stays absent.
            if params != {"threadId": ACTIVE, "turnId": TURN, "itemIds": ["file-missing"]}:
                self.errors.append("unexpected approval context read")
            return {"data": []}
        return await super().rpc(ws, method, params)

    async def stage(self, action):
        assert action == STEPS[len(self.steps)]
        assert self.clients and not self.responses
        self.steps.append(action)
        if action in {"ready", "cancel"}:
            assert self.pending["id"] == (42 if action == "ready" else self.steps[-2])
            await self.resolve()
            return
        assert self.pending is None
        if action == "final":
            return
        if action == "file":
            await self.emit(
                "item/started",
                turnId=TURN,
                item={
                    "id": "file",
                    "type": "fileChange",
                    "status": "inProgress",
                    "changes": [
                        {
                            "path": "/synthetic/answer/sample.txt",
                            "kind": {"type": "update", "move_path": None},
                            "diff": "-prior\n+new",
                        }
                    ],
                },
            )
        self.pending = sample(action)
        await self.broadcast(self.pending)

    def verify(self, mode):
        reads = self.calls("thread/items/read")
        if mode == "python":
            assert reads
        assert all(r == {"threadId": ACTIVE, "turnId": TURN, "itemIds": ["file-missing"]} for r in reads)
        with patch("interaction_pair.READS", READS | {"thread/items/read"}):
            self.verify_exchange(STEPS, [])


if __name__ == "__main__":
    run_single(ContextTarget, "interaction_context_pair.mjs", __doc__)
