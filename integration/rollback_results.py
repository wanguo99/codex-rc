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
PRE_BOUNDARY = (
    "FE7-devices W18-660 FE7-replay W18-272 FE7-read FE7-reconnect W18-764 "
    "W18-631 W18-765 W18-647 W18-768 FE7-cancel FE7-expired"
).split()
ERROR_KINDS = {"TypeError", "AbortError", "ReferenceError", "SyntaxError", "resize", "load", "other"}


def boundary_detail(data):
    """The combined guard covers two causes. Never export URLs, payloads or browser messages."""
    require(
        type(data) is dict and set(data) == {"blocked", "errors", "categories"}, "Unexpected guard fields"
    )
    blocked, errors, categories = data["blocked"], data["errors"], data["categories"]
    require(
        all(type(n) is int and n >= 0 for n in (blocked, errors))
        and blocked + errors > 0
        and type(categories) is list
        and len(categories) == errors
        and all(isinstance(k, str) and k in ERROR_KINDS for k in categories),
        "Unreviewed guard diagnostics",
    )
    return dict(blocked=blocked, errors=errors, categories=categories)


def review(row, mode, batch):
    name = row["restored"]
    if "boundary" in row:
        require(not row["passed"] and row.get("failure") == "FE3.account.scope", "Guard and result differ")
        boundary_detail(row["boundary"])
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
    elif row.get("failure") == "FE3.account.scope":
        # The paired fixture reports the same guard for a blocked request or a page
        # exception. Retain the failed observation without inferring which happened.
        require(
            row["passed"] is False
            and row["exit"] == 1
            and mode == "auto"
            and name == "A"
            and batch["batch"] == "0758f07e88b04e8ab9c79280b0d73ac0"
            and row["engine"] == "webkit"
            and row["view"] == "touch"
            and row["browser"] == "27.2"
            and row["checks"] == PRE_BOUNDARY
            and connection["state"] == "online"
            and connection["browserLine"] == 35
            and connection["authAttempts"] == connection["replays"] == 1
            and connection["responses"] == 2,
            "Review changed post-interaction boundary",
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
        **({"boundary": row["boundary"]} if "boundary" in row else {}),
        **({"failure": row["failure"]} if row.get("failure") == "FE3.account.scope" else {}),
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


def boundary_rechecks(batch, rows, folders):
    require(
        len({p.resolve(strict=True) for p in folders}) == len(folders)
        and sum(r.get("failure") == "FE3.account.scope" for r in rows) == 1,
        "Need first boundary observation and independent rechecks",
    )
    results = []
    for folder in folders:
        lines = (folder / "results.jsonl").read_text().splitlines()
        require(len(lines) == 1, "Recheck only the affected input")
        row = review(json.loads(lines[0]), "auto", batch)
        require(
            (row["group"], row["engine"], row["view"], row["browser"]) == ("A", "webkit", "touch", "27.2")
            and (not row["passed"] or row["checks"] == PRE_BOUNDARY + ["FE3.account.scope"] * 2),
            "Wrong boundary recheck",
        )
        results.append(row)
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
    p.add_argument("--boundary-rechecks", nargs="+", type=Path)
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
    if a.boundary_rechecks:
        result["boundaryRechecks"] = boundary_rechecks(data, rows, a.boundary_rechecks)
    with a.output.open("x") as stream:
        print(json.dumps(result, sort_keys=True, indent=2), file=stream)


if __name__ == "__main__":
    main()
