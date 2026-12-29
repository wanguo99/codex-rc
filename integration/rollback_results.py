"""Check recovery counters and outcomes without importing scratch paths or exception text."""

import argparse
import json
from itertools import product
from pathlib import Path
import re

from batch import read_pins
from paired import CLIENTS, ENGINES, ID
from scripts.build.common import require
from verify_matrix import checked

COUNTS = dict(
    approved_bindings=1,
    central_operations=5,
    connection_attempts=1,
    target_credentials=0,
    target_grants=1,
    target_passwords=1,
    target_recovery=0,
    targets=1,
    users=1,
    web_sessions=2,
    workspaces=1,
)
STATUSES = ["unknown", "confirmed", "rejected", "submitting", "awaiting_confirmation"]
VIEWS = ("desktop", "touch")


def review(row, mode, batch):
    name = row["restored"]
    require(name in tuple("ABCD") and (mode == "auto" or name in ("C", "D")), "Unexpected service")
    pair = "AC" if name in ("A", "C") else "ABD"
    require(
        row["runs"] == {g: batch["groups"][g]["run"] for g in pair}
        and row["batch"] == batch["batch"]
        and row["assets"] is True,
        "Wrong batch",
    )
    require(
        row["rollback"] == row["source"] == COUNTS
        and row["imported"] == COUNTS | dict(web_sessions=0)
        and row["independentInstances"] is row["authorityUnchanged"] is True,
        "Different state",
    )
    require(
        row["profileRevisions"] == [0, 1, 2]
        and row["pendingConverted"] == 2
        and row["testedStates"] == STATUSES,
        "Missing migration steps",
    )
    require(
        re.fullmatch(r"[0-9.]+", row["browser"]) and all(ID.fullmatch(k) for k in row["checks"]),
        "Unexpected browser fields",
    )
    connection = row["connection"]
    require(
        connection["policy"] == "legacy"
        and connection["priorVerification"] is True
        and connection["error"] is connection["manuallyDisconnected"] is False
        and connection["manual"] is (mode == "manual")
        and connection.get("afterManualRestart", False) is (mode == "restart"),
        "Wrong connection variant",
    )
    require(
        all(
            type(connection[k]) is int and connection[k] >= 0
            for k in ("authAttempts", "replays", "responses", "browserLine")
        ),
        "Invalid counts",
    )
    if row["passed"] is True:
        require(
            row["exit"] == 0
            and CLIENTS <= set(row["checks"])
            and connection["state"] == "online"
            and connection["authAttempts"] > 0
            and connection["responses"] == 2
            and connection["replays"] > 0
            and not connection["browserLine"]
            and "failure" not in row,
            "Incomplete browser success",
        )
    else:
        require(
            row["passed"] is False
            and row["exit"] == 1
            and row.get("failure") == "login"
            and not row["checks"]
            and connection["state"] == "offline"
            and connection["browserLine"] == 133
            and connection["authAttempts"] == connection["responses"] == connection["replays"] == 0,
            "Additional failure needs separate review",
        )
    return dict(
        group=name,
        mode=mode,
        engine=row["engine"],
        view=row["view"],
        browser=row["browser"],
        passed=row["passed"],
        checks=row["checks"],
        state=connection["state"],
        authAttempts=connection["authAttempts"],
        replays=connection["replays"],
        responses=connection["responses"],
        browserLine=connection["browserLine"],
        runs=row["runs"],
    )


def observations(batch, web, mode, raw):
    groups = web if mode == "auto" else web[1:]
    cases = set(product(groups, ENGINES, VIEWS))
    results = []
    for row in raw:
        key = (row["restored"], row["engine"], row["view"])
        require(key in cases, "Repeated or unselected recovery scenario")
        cases.remove(key)
        results.append(review(row, mode, batch))
    require(not cases, "Missing recovery scenarios")
    return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pins", type=Path)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("web", choices=("AC", "BD"))
    p.add_argument("auto", type=Path)
    p.add_argument("manual", type=Path)
    p.add_argument("restart", type=Path)
    a = p.parse_args()
    data = checked(a.matrix.absolute())
    require(read_pins(a.pins) == {k: r["commit"] for k, r in data["branches"].items()}, "Unexpected pins")
    rows = []
    for mode in ("auto", "manual", "restart"):
        file = getattr(a, mode) / "results.jsonl"
        found = observations(data, a.web, mode, [json.loads(l) for l in file.read_text().splitlines()])
        print(mode, len(found), sum(s["passed"] for s in found))
        rows.extend(found)
    result = dict(
        batch=data["batch"],
        web=a.web,
        sourceProgram=data["groups"]["A"]["run"],
        source=COUNTS,
        imported=COUNTS | dict(web_sessions=0),
        rollback=COUNTS,
        priorVerification=True,
        pendingConverted=2,
        profileRevisions=[0, 1, 2],
        testedStates=STATUSES,
        unchangedAuthority=True,
        defaultPolicy="legacy",
        manualDisconnect=False,
        independentInstances=True,
        results=rows,
    )
    with a.output.open("x") as stream:
        print(json.dumps(result, sort_keys=True, indent=2), file=stream)


if __name__ == "__main__":
    main()
