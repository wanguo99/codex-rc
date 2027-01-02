"""Check W18 decisions against one synthetic daemon. No actual command, tool, file or permission operation.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/interaction_approvals_pair.py --family permission
Run once per family. Add --narrow and/or --rust-binary PATH for the matching frontend/dist.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from interaction_pair import InteractionTarget
from rust_fixture import ACTIVE, TURN
from single_target import run

# Ordered like the mainline W18 inventory. Each triplet uses pointer, Enter and Space.
STANDARD = ("accept", "acceptForSession", "decline", "cancel")
COMPACT = ("accept", "decline", "cancel")
PERMISSION = ("accept", "decline")
FAMILIES = {
    # family: first expanded W number, legal decisions, first compact W number, compact decisions
    "command": (71, STANDARD, 215, COMPACT),
    "writeStdin": (83, STANDARD, 224, COMPACT),
    "humanCommand": (95, COMPACT, 233, COMPACT),
    "network": (104, COMPACT, 242, COMPACT),
    "file": (113, STANDARD, 251, COMPACT),
    "permission": (125, PERMISSION, 260, PERMISSION),
    "mcp": (131, ("accept", "acceptForSession", "acceptAlways", "cancel"), 266, ("accept", "cancel")),
}
ALREADY_COVERED = {77, 78, 79, 219, 220}  # interaction_forms_pair
METHODS = {
    "file": "item/fileChange/requestApproval",
    "permission": "item/permissions/requestApproval",
    "mcp": "mcpServer/elicitation/request",
}
GRANTS = {
    "fileSystem": {"read": ["/synthetic/view"], "write": ["/synthetic/answer"]},
    "network": {"enabled": True},
}


def cases(family, rust, *, require_full=False):
    # Isolate keyboard combinations in their own run, within the ordinary read budget.
    if family == "shortcuts":
        for panel, offset in (("expanded", 886), ("inline", 918)):
            for i, modifier in enumerate(("Shift", "Control", "Alt", "Meta")):
                yield (f"W18-{offset + i}", panel, "accept", f"{modifier}+Enter")
                yield (f"W18-{offset + 4 + i}", panel, "decline", f"{modifier}+Space")
        return
    first, choices, compact, quick = FAMILIES[family]
    for panel, start, options in (
        ("expanded", first, choices),
        ("compact", compact, quick),
        ("inline", first + 72, choices),
    ):
        if rust and not require_full and family == "mcp":
            # A single unsupported request per surface, never invent absent actions.
            yield (f"blocked-{panel}", panel, None, None)
            continue
        for i, choice in enumerate(options):
            if rust and not require_full and family == "writeStdin" and choice == "acceptForSession":
                yield (f"blocked-{panel}", panel, choice, None)
                continue
            for j, key in enumerate(("pointer", "Enter", "Space")):
                number = start + 3 * i + j
                if number not in ALREADY_COVERED:
                    yield (f"W18-{number:03d}", panel, choice, key)


def decision(family, case):
    name, panel, choice, _ = case
    params = {
        "threadId": ACTIVE,
        "turnId": TURN,
        "itemId": name,
        "cwd": "/synthetic",
        "reason": "Fixture " + name,
    }
    if family == "mcp":
        params.update(
            mode="form",
            serverName="synthetic",
            message="Fixture " + name,
            requestedSchema={"type": "object", "properties": {}},
            _meta={
                "codex_approval_kind": "mcp_tool_call",
                "tool_name": "inactive",
                "persist": ["session", "always"],
                "tool_params_display": [{"name": "sample", "value": "display only"}],
            },
        )
    elif family == "permission":
        params["permissions"] = GRANTS
    else:
        legal = FAMILIES[family][1]
        if panel == "compact" and choice == "cancel":
            legal = ("accept", "cancel")
        params["availableDecisions"] = list(legal)
        if family == "file":
            params["grantRoot"] = "/synthetic/answer"
        elif family == "network":
            params["networkApprovalContext"] = {"host": "fixture.invalid", "protocol": "https"}
        else:
            params.update(kind=family, command="Display label " + name)
    method = METHODS.get(family, "item/commandExecution/requestApproval")
    return {"id": name, "method": method, "params": params}


def expected(family, choice):
    if family == "permission":
        return {"permissions": GRANTS if choice == "accept" else {}, "scope": "turn"}
    if family != "mcp":
        return {"decision": choice}
    if choice == "cancel":
        return {"action": "cancel", "content": None, "_meta": {"codex_approval_cancellation_reason": "user"}}
    result = {"action": "accept", "content": None}
    if choice != "accept":
        result["_meta"] = {"persist": {"acceptForSession": "session", "acceptAlways": "always"}[choice]}
    return result


class ApprovalTarget(InteractionTarget):
    def __init__(self, home, family, rows):
        super().__init__(home)
        self.family = family
        self.rows = {row[0]: row for row in rows}
        self.sequence = ("ready", *(step for name in self.rows for step in (name, "next")), "final")
        self.expected = []

    async def stage(self, action):
        assert action == self.sequence[len(self.steps)]
        assert self.clients
        self.steps.append(action)
        if action == "ready":
            assert self.pending["id"] == 42
            await self.resolve()
        elif action == "next":
            name = self.steps[-2]
            if name.startswith("blocked-"):
                assert self.pending["id"] == name
                await self.resolve()
            else:
                assert self.pending is None
                choice = self.rows[name][2]
                self.expected.append({"id": name, "result": expected(self.family, choice)})
        else:
            assert self.pending is None
            if action != "final":
                if self.family == "file":
                    await self.emit(
                        "item/started",
                        turnId=TURN,
                        item={
                            "id": action,
                            "type": "fileChange",
                            "status": "inProgress",
                            "changes": [
                                {
                                    "path": "/synthetic/answer/sample.txt",
                                    "kind": {"type": "update", "move_path": None},
                                    "diff": "-prior\n+" + action,
                                }
                            ],
                        },
                    )
                self.pending = decision(self.family, self.rows[action])
                await self.broadcast(self.pending)
        assert self.responses == self.expected

    def verify(self, mode):
        self.verify_exchange(self.sequence, self.expected)
        assert len(self.responses) == sum(not name.startswith("blocked-") for name in self.rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--family", required=True, choices=(*FAMILIES, "shortcuts"))
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    rows = list(cases(args.family, bool(binary)))
    assert len(set(r[0] for r in rows)) == len(rows)
    family = "command" if args.family == "shortcuts" else args.family
    config = json.dumps({"family": family, "section": args.family, "rows": rows})
    with (
        tempfile.TemporaryDirectory(prefix="fe7a-") as folder,
        patch.dict(os.environ, {"RC_TEST_APPROVAL_SERIES": config}),
    ):

        def factory(home):
            return ApprovalTarget(home, family, rows)

        asyncio.run(run(Path(folder), binary, args.narrow, factory, "interaction_approvals_pair.mjs"))


if __name__ == "__main__":
    main()
