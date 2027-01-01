"""Validate 023 RPC deadline and the isolated grant withdrawal without merging these cases."""

import argparse
import json
from pathlib import Path
import re

from batch import require
from candidate_controls import bound
from message_states import unique
from order_023_seen_results import read
from preflight_probe_report import exact
import quota_access_023 as probe
import quota_scope_023_results as scope
import quota_service_023_results as service
from scripts.build.common import digest


def validate(rows):
    require(len(rows) == 5, "Missing controls")
    timeout, _, revoked, repeat, _ = rows
    elapsed = timeout["elapsedMs"]
    require(type(elapsed) is int and 20000 <= elapsed < 26000, "Unconfirmed service timeout")
    expected = []
    for row, label, count in ((timeout, "timeout", 1), (revoked, "owner-lost", 3), (repeat, "repeat", 3)):
        status = row["status"]
        require(type(status) is int and row["code"] in scope.REFUSALS.get(status, ()), "Unrecognized refusal")
        item = dict(
            case=label,
            status=status,
            code=row["code"],
            hidden=True,
            envelope=True,
            stub=False,
            native=count,
            loginStable=True,
        )
        if label == "timeout":
            item.update(elapsedMs=elapsed, onlineSameEpoch=True, sentLate=True)
        elif label == "owner-lost":
            item.update(ownerRemoved=True, bindingEnabled=True, sentLate=True)
        expected.append(item)
    expected.insert(
        1,
        dict(
            case="recovery", native=2, loginStable=True, onlineSameEpoch=True, fresh=True, authentications=1
        ),
    )
    expected.append(dict(case="complete", native=3, writes=0))
    exact(rows, expected, "Missing control conditions or unrecognized fields")
    return {row["case"]: int(row["status"] == 401) for row in (timeout, revoked, repeat)}


def cases(group, raw, *, revoke):
    require(revoke and group in ("B", "D"), "Wrong access probe")
    lines = raw.splitlines()
    if group == "B":
        require(
            len(lines) == 9
            and lines[0] == "Codex RC configuration is valid."
            and re.fullmatch("HTTPS certificate SHA-256: [a-f0-9]{64}", lines[1])
            and lines[-2] == "INT packaged",
            "Incomplete package log",
        )
        lines = lines[2:-2] + lines[-1:]
    require(
        len(lines) == 6
        and lines.pop() == "PASS: 10 v2 HTTP operations validated against the reference route models"
        and all(line.startswith("Q23 ") for line in lines),
        "Incomplete model checks",
    )
    rows = [json.loads(line[4:], object_pairs_hook=unique) for line in lines]
    validate(rows)
    return rows


def collect(matrix, folder):
    archive = bound(service.archive, control=probe, evidence=cases)
    live = archive(service.driver.candidate(matrix), folder, revoke=True)
    require(all(digest(folder / "src" / k) == v for k, v in probe.FIXTURES.items()), "Changed control source")
    verdict = {group: validate(live["observations"][group]) for group in "BD"}
    return dict(
        issue="INT-100",
        scope="rpc-timeout-and-grant-withdrawal-with-active-web-session",
        live=live,
        controlExit=verdict,
        ruleExit=max(max(v.values()) for v in verdict.values()),
        reference=probe.FIXTURES,
        support={
            p.name: digest(p)
            for p in map(
                Path,
                (
                    __file__,
                    scope.__file__,
                    service.__file__,
                    service.driver.__file__,
                    service.control.__file__,
                ),
            )
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    receipt = collect(a.matrix.resolve(strict=True), a.folder)
    if a.check:
        exact(read(a.output), receipt, "Changed INT-100 access receipt")
    else:
        with a.output.open("x") as f:
            print(json.dumps(receipt, indent=2, sort_keys=True), file=f)
    print("INT-100", receipt["controlExit"])
    raise SystemExit(receipt["ruleExit"])
