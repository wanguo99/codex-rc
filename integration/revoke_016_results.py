"""Verify raw 016 mock tests and distinguish the selected request from the stale reply."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import require
from candidate_controls import bound
from engineering import tap
from scripts.build.common import digest, read
import revoke_016 as tests
import scope_012_results as receipt
from terminal_revoke_results import exact, observation, PATH as BEFORE, reference

PATH = tests.PUBLIC / "controls.json"
OLD = "3fc440d5502727b1342a810cd30e118b42f749b69e401dc872df7e219c23aec6"


def stages(key, data):
    mode = key.rsplit("-", 1)[1]
    # The old 'matched' control accepted the current result. The new script
    # must now select this same response by request identity, before reading it.
    actual = "late" if mode == "again" else mode
    require(actual in tests.MODES and data["mode"] == actual, "Wrong delivery order")
    expected = "matched" if actual == "late" else actual

    def compare(recorded, model):
        model["mode"] = actual
        # The fourth startup response arrived just after the listener was
        # installed, still before the held (fifth) response was generated.
        # Preserve this exact order without changing any collected event.
        if key in {"B-chromium-early", "B-chromium-late"}:
            require(len(model["observations"]) == 6 and model["held"] == 5, "Wrong startup sample")
            model["observations"][3]["delivery"] = 1
        exact(recorded, model)

    bound(observation, exact=compare)(expected, data)


def parse(lane, key, code, text, _served):
    require(key in tests.profiles(lane) and type(code) is int and code == 0, "Review the private failure")
    titles = re.findall(r"^ok [0-9]+ - (.*)$", text, re.M)
    commands = key.endswith("-commands")
    count = 4 if commands else 1
    exact(tap(text), dict(tests=count, **{"pass": count}, fail=0, cancelled=0, skipped=0, todo=0))
    require(
        len(titles) == count and not re.search(r"^# Error:|unhandledRejection|uncaughtException", text, re.M),
        "Unexpected browser failure",
    )
    if commands:
        require(
            all(t.startswith("W21-007 ") for t in titles) and len(set(titles)) == 4,
            "Missing command coverage",
        )
    else:
        require(titles == [tests.base.TITLE], "Wrong terminal test")
    samples = re.findall(r"^# REVOKE (.*)$", text, re.M)
    require(len(samples) == int(not commands and not key.endswith("-original")), "Invalid observation count")
    row = dict(result="passed")
    if samples:
        data = row["evidence"] = json.loads(samples[0])
        stages(key, data)
    return row


def source():
    require(digest(BEFORE) == OLD, "Changed 014 evidence")
    return dict(
        **tests.source(), prior=OLD, reader=digest(Path(__file__)), rawReader=digest(Path(receipt.__file__))
    )


def validate(data):
    exact(sorted(data), ["results", "source"])
    exact(data["source"], source())
    record = data["results"]
    profiles = tests.profiles(tests.LANE)
    exact(record["counts"], dict(passed=len(profiles)))
    require(
        set(record) == {"counts", "results", "ledger"} and set(record["results"]) == set(profiles),
        "Missing mock profile",
    )
    previous = None
    ledger = sha256()
    for key in profiles:
        row = record["results"][key]
        observed = not key.endswith(("-commands", "-original"))
        require(
            set(row) == set(reference.FIELDS) | {"result"} | ({"evidence"} if observed else set()),
            "Invalid record",
        )
        start, finish = (datetime.fromisoformat(row[k]) for k in ("start", "finish"))
        require(
            start.tzinfo == finish.tzinfo == timezone.utc
            and start < finish
            and (previous is None or start > previous)
            and re.fullmatch("[0-9a-f]{64}", row["log"])
            and row["label"] == key
            and type(row["exit"]) is int
            and row["exit"] == 0
            and row["result"] == "passed",
            "Invalid attempt",
        )
        previous = finish
        if observed:
            stages(key, row["evidence"])
        ledger.update((json.dumps({k: row[k] for k in reference.FIELDS}, sort_keys=True) + "\n").encode())
    require(record["ledger"] == ledger.hexdigest(), "Wrong run breakdown")


def collect(matrix, folder):
    _, meta = tests.binding(matrix)
    output = bound(receipt.readout, pair=parse)(folder, tests.LANE, meta, tests.profiles(tests.LANE))
    return dict(source=source(), results=output)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw", type=Path, nargs=2)
    cli.add_argument("--publish", action="store_true")
    args = cli.parse_args()
    data = collect(*args.raw) if args.raw else read(PATH)
    validate(data)
    if args.publish:
        require(args.raw, "Use independent logs")
        with PATH.open("x") as out:
            print(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2), file=out)
    exact(read(PATH), data)
    print(data["results"]["counts"])
