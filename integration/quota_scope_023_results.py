"""Recheck the negative controls for INT-100, preserving blocked attempts separately."""

import argparse
import json
from pathlib import Path
import re

from batch import require
from candidate_controls import bound
from message_states import unique
from order_023_seen_results import read
from preflight_probe_report import exact
import quota_scope_023 as probe
import quota_service_023_results as service
from scripts.build.common import digest

REFUSALS = {
    401: {"AUTH_REQUIRED", "SESSION_REQUIRED", "HTTP_401"},
    403: {"HTTP_403", "FORBIDDEN"},
    404: {"HTTP_404"},
    409: {"STALE_SCOPE", "HTTP_409"},
    503: {"TARGET_READ_UNAVAILABLE", "HTTP_503", "SERVICE_UNAVAILABLE"},
}
DENIED = b"bwrap: loopback: Failed to create NETLINK_ROUTE socket: Operation not permitted\n"


def validate(rows):
    require(len(rows) == 4, "Missing controls")
    expected = [
        None,
        dict(case="fresh", native=2, available=True, replacement=True),
        None,
        dict(case="complete", native=3, writes=0),
    ]
    for i, case in ((0, "epoch"), (2, "transport")):
        row = rows[i]
        require(
            type(row["status"]) is int and row["code"] in REFUSALS.get(row["status"], ()), "Review rejection"
        )
        fields = ["onlineAfter", "sameEpochAfter"]
        if i == 0:
            fields += ["socketAccepted", "pendingAfterReconnect"]
        require(all(type(row[k]) is bool for k in fields), "Invalid observations")
        expected[i] = dict(
            case=case,
            status=row["status"],
            code=row["code"],
            requestIdPresent=True,
            sessionStable=True,
            nativeAccountStable=True,
            hidden=True,
            native=i + 1,
            onlineAfter=row["onlineAfter"] if i else True,
            sameEpochAfter=row["sameEpochAfter"] if i else False,
            pendingAfterReconnect=None if i else row["pendingAfterReconnect"],
            socketAccepted=None if i else row["socketAccepted"],
        )
    exact(rows, expected, "Missing control conditions or unexpected log content")
    return {rows[i]["case"]: int(rows[i]["status"] == 401) for i in (0, 2)}


def cases(group, raw, *, revoke):
    require(revoke and group in ("B", "D"), "Wrong probe")
    lines = raw.splitlines()
    if group == "B":
        require(
            len(lines) == 8
            and lines[0] == "Codex RC configuration is valid."
            and re.fullmatch("HTTPS certificate SHA-256: [a-f0-9]{64}", lines[1])
            and lines[-2] == "INT packaged",
            "Incomplete package log",
        )
        lines = lines[2:-2] + lines[-1:]
    require(
        len(lines) == 5
        and lines.pop() == "PASS: 10 v2 HTTP operations validated against the reference route models"
        and all(line.startswith("Q23 ") for line in lines),
        "Incomplete model checks",
    )
    rows = [json.loads(line[4:], object_pairs_hook=unique) for line in lines]
    validate(rows)
    return rows


def initial(folder, live):
    first = read(folder / "result.json")
    require(
        re.fullmatch("[a-f0-9]{32}", first["attempt"]) and first["attempt"] != live["attempt"],
        "Wrong attempt",
    )
    rows = {}
    for group in "BD":
        out, err = folder / (group + ".out"), folder / (group + ".err")
        require(out.read_bytes() == b"" and err.read_bytes() == DENIED, "Review initial attempt")
        rows[group] = dict(
            live["rows"][group], state="failed", output=digest(out), errors=digest(err), exit=1
        )
    expected = {key: live[key] for key in ("pins", "batch", "tool", "probe")}
    exact(first, dict(expected, attempt=first["attempt"], rows=rows), "Changed initial inputs")
    return dict(first, receipt=digest(folder / "result.json"), observation="not-run", reason="bwrap-loopback")


def collect(matrix, folder, blocked=None):
    archive = bound(service.archive, control=probe, evidence=cases)
    live = archive(service.driver.candidate(matrix), folder, revoke=True)
    verdict = {group: validate(live["observations"][group]) for group in "BD"}
    return dict(
        issue="INT-100",
        scope="valid-web-session-must-not-be-classified-as-401",
        blocked=initial(blocked, live) if blocked else None,
        live=live,
        controlExit=verdict,
        ruleExit=max(max(v.values()) for v in verdict.values()),
        support={
            p.name: digest(p)
            for p in map(
                Path, (__file__, service.__file__, service.driver.__file__, service.control.__file__)
            )
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument(
        "--blocked", type=Path, help="First attempt if bwrap failed to initialize the private loopback"
    )
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    receipt = collect(a.matrix.resolve(strict=True), a.folder, a.blocked)
    if a.check:
        exact(read(a.output), receipt, "Changed INT-100 control receipt")
    else:
        with a.output.open("x") as f:
            print(json.dumps(receipt, indent=2, sort_keys=True), file=f)
    print("INT-100", receipt["controlExit"])
    raise SystemExit(receipt["ruleExit"])
