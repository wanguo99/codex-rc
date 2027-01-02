"""Replay only the local 014 B revoked-terminal evidence. Never launch a browser."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import require
from candidate_controls import bound
import check_014_results as reference
from engineering import tap
from historical_collectors import check_collector
from scripts.build.common import digest, read
import scope_012_results as receipt
import terminal_revoke as base
import terminal_revoke_probe as probe

PATH = base.batch.PUBLIC / "revoke.json"
LANES = {base.LANE: base, probe.LANE: probe}
EXTRA = {"launcher", "terminal", "engineering", "observer", "probes"}
FIRST = dict(index=27, line=93, expected=False, actual=True, postTestAbort=True, responseOrderKnown=False)
TOOLS = {
    "terminal_revoke.py": "4d9783b65335e988c0ce260d2f9bcd74979b9937be12102d7321b73aef5f0ac6",
    "terminal_revoke_probe.py": "f8f87d4e50a249bf1e8ad463cdd953b3027c1939f96b0fd8806c0b9c21bf511e",
    "check_014_results.py": "0e82273d6591f659ca2e8def3ba01a757ddc47d2d494c9d9a76a3ec2ebbbb61a",
}


def exact(actual, expected):
    # Counts are integers. Never accept 0, 1 or null in place of a flag.
    require(json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True), "Unexpected evidence")


def collector():
    for name, value in TOOLS.items():
        require(digest(base.HERE / name) == value, "Different terminal collector")
    return reference.tools() | TOOLS | {Path(__file__).name: digest(Path(__file__))}


def observation(mode, evidence):
    """Check the observed order, distinguishing generation from delivery and selection."""
    require(mode in probe.MODES and isinstance(evidence, dict), "Unknown control")
    rows = evidence.get("observations")
    require(isinstance(rows, list) and len(rows) >= 2, "Missing roster receipts")
    # This 014 sample has ordinary replies, at most one held reply, then one new state.
    held = len(rows) - 1 if mode != "passive" else 0
    crossed = mode in ("late", "matched")
    changed = 2 * len(rows) - 1 - int(crossed)
    responses = []
    for i in range(1, len(rows) + 1):
        fresh = i == len(rows)
        delayed = i == held and crossed
        responses.append(
            dict(
                number=i,
                generated=2 * i - 1 + int(fresh),
                delivered=2 * i + int(fresh or delayed),
                phase=2 if fresh else int(i == held),
                delivery=2 if fresh or delayed else int(i == held),
                grant=not fresh,
                online=True,
                revision=1,
                restricted=False,
                status=200,
            )
        )
    late = mode == "late"
    exact(
        evidence,
        dict(
            mode=mode,
            observations=responses,
            held=held,
            changedAt=changed,
            closedAt=2 * len(rows) + 2,
            selected=held if late else len(rows),
            selectedGrant=late,
            mismatched=late,
            sameEpoch=True,
            checked=True,
            detached=True,
            socketClosed=1,
            panes=0,
            writes=0,
            scans=0,
            traffic=dict(
                connections=1, bytes=0, opens=1, closes=1, total=2, commands=0, lifecycle=0, settings=0
            ),
        ),
    )


def parse(lane, label, code, text, served):
    require(label in LANES[lane].profiles(lane), "Wrong selected case")
    mode = label.split("-")[-1]
    failed = bool(code)
    expected = {
        "tests": 1,
        "pass": int(not failed),
        "fail": int(failed),
        "skipped": 0,
        "cancelled": 0,
        "todo": 0,
    }
    if failed:
        expected["failedTests"] = [1]
    exact(tap(text, failed=failed), expected)
    require(
        re.findall(r"^(?:not )?ok .*", text, re.M) == [("not " if failed else "") + "ok 1 - " + base.TITLE]
        and re.findall(r"^1\.\..*", text, re.M) == ["1..1"]
        and not re.search(r"^# Error:|unhandledRejection|uncaughtException", text, re.M),
        "Incomplete or unexpected single-test result",
    )
    lines = re.findall(r"^# REVOKE (.*)$", text, re.M)
    require(len(lines) == int(lane == probe.LANE), "Missing or duplicate terminal observation")
    require(type(code) is int and code == int(mode == "late"), "Unclassified terminal result")
    if failed:
        require(
            all(
                t in text
                for t in (
                    "revoke-late.test.mjs:106:20",
                    "code: 'ERR_ASSERTION'",
                    "expected: false",
                    "actual: true",
                    "operator: 'strictEqual'",
                )
            ),
            "Different first failing assertion",
        )
    row = dict(result="assertion-failed" if failed else "passed")
    if lines:
        row["evidence"] = json.loads(lines[0])
        observation(mode, row["evidence"])
    return row


def validate_attempts(lane, attempts, last=None):
    labels = LANES[lane].profiles(lane)
    pending = [k for k in labels if k.endswith("-late")]
    require(set(attempts) == ({"first", "retry"} if pending else {"first"}), "Retest selection")
    for phase, keys in (("first", labels), ("retry", pending)):
        if not keys:
            continue
        attempt = attempts[phase]
        results = attempt["results"]
        require(set(attempt) == {"ledger", "results", "counts"} and set(results) == set(keys), "Missing case")
        exact(attempt["counts"], dict(Counter(v["result"] for v in results.values())))
        ledger = sha256()
        for label in keys:
            row = results[label]
            start, end = (datetime.fromisoformat(row[k]) for k in ("start", "finish"))
            require(
                start.tzinfo == end.tzinfo == timezone.utc
                and (last is None or start > last)
                and end > start
                and re.fullmatch("[0-9a-f]{64}", row["log"]),
                "Invalid order or log",
            )
            last = end
            failed = label in pending
            require(
                row["label"] == label
                and type(row["exit"]) is int
                and row["exit"] == int(failed)
                and row["result"] == ("assertion-failed" if failed else "passed")
                and set(row)
                == set(reference.FIELDS) | {"result"} | ({"evidence"} if lane == probe.LANE else set()),
                "Unexpected attempt or reclassified failure",
            )
            if lane == probe.LANE:
                observation(label.split("-")[-1], row["evidence"])
            entry = {k: row[k] for k in reference.FIELDS}
            ledger.update((json.dumps(entry, sort_keys=True) + "\n").encode())
        require(ledger.hexdigest() == attempt["ledger"], "Private ledger differs")
    return last


def validate(data):
    require(
        set(data) == {"source", "collector", "engineeringFirst", "runtime", "lanes"}
        and data["runtime"] is False
        and set(data["lanes"]) == set(LANES),
        "Different scope",
    )
    exact(data["engineeringFirst"], FIRST)
    check_collector(data["collector"], collector())
    source = data["source"]
    reference.validate_source({k: v for k, v in source.items() if k not in EXTRA})
    exact({k: source[k] for k in EXTRA}, {k: v for k, v in probe.fingerprints().items() if k in EXTRA})
    last = None
    for lane in LANES:
        last = validate_attempts(lane, data["lanes"][lane], last)


def collect(matrix, root, log):
    base.inspect_log(log)
    _, meta = probe.binding(matrix)
    load = bound(receipt.readout, pair=parse)
    data = dict(source=meta, collector=collector(), engineeringFirst=FIRST, runtime=False, lanes={})
    for lane, module in LANES.items():
        source = (
            meta if lane == probe.LANE else {k: v for k, v in meta.items() if k not in ("observer", "probes")}
        )
        labels = module.profiles(lane)
        result = data["lanes"][lane] = dict(first=load(root / lane, lane, source, labels))
        retry = [k for k in labels if result["first"]["results"][k]["exit"]]
        if retry:
            result["retry"] = load(root / (lane + "-retry"), lane, source, retry, True)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "root", "log"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--publish", action="store_true")
    a = parser.parse_args()
    private = (a.matrix, a.root, a.log)
    require(all(private) or not (any(private) or a.publish), "All private inputs required")
    data = collect(*(p.absolute() for p in private)) if all(private) else read(PATH)
    validate(data)
    if a.publish:
        with PATH.open("x") as stream:
            print(json.dumps(data, sort_keys=True, indent=2), file=stream)
    exact(data, read(PATH))
    for lane, attempts in data["lanes"].items():
        for key, attempt in attempts.items():
            print(lane, key, attempt["counts"])


if __name__ == "__main__":
    main()
