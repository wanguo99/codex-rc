"""Verify both 022 A runs before publishing the INT-060 measurements. Exit 1 for known discrepancies."""

import argparse
import json
from pathlib import Path
import re

from batch import require
from message_states import unique
from preflight_probe_report import exact
import quota_original_022 as base
import quota_original_022_resume as resume
from scripts.build.common import digest

NAMES = (
    "success",
    "401",
    "403",
    "retry-success",
    "persistent-body",
    "persistent-headers",
    "disconnect-idle",
    "disconnect-backoff",
    "late-early-success",
    "late-limits-success",
    "late-limits-error",
    "late-pending-success",
    "late-pending-error",
)
DOC = base.MATRIX.parent / "quota-original.json"


def source(row, name):
    """Require the entire response sequence, including the H070 continuation and stale flag."""
    reads = [0, 30000]
    limits = pending = reads
    samples = [[29999, 2, False], [30000, 3, False]]
    extra = {}
    reasons = []
    if name in ("401", "403"):
        reads = limits = [-30000, 0, 30000]
        pending = [-30000, 30000]
        samples = [[-30000, 1, False], [29999, None, False], [30000, 3, False]]
    elif name == "retry-success":
        limits, pending = [0, 350, 30000], [350, 30000]
        samples[0][1] = 3
    elif name in ("persistent-body", "persistent-headers"):
        limits = row["h064"]
        require(
            isinstance(limits, list)
            and len(limits) >= 2
            and all(type(t) is int for t in limits)
            and limits[0] == 0
            and limits[-1] == 30000
            and limits == sorted(limits)
            and all(0 < t < 12000 for t in limits[1:-1]),
            "Invalid H064 time",
        )
        if len(limits[:-1]) > 2:
            reasons.append("retry-limit")
        pending = [30000]
        samples[0][1] = None
    elif name == "disconnect-idle":
        extra = dict(aborted=False)
        samples = [[200, 2, True], [29999, 2, True], [30000, 3, False]]
    elif name == "disconnect-backoff":
        extra = dict(aborted=True)
        reads = limits = [0, 349] if row["business"] == [0, 349] else [0, 30000]
        pending = reads[1:]
        samples = [[200, None, False], [29999, 3 if reads[-1] < 30000 else None, False], [30000, 3, False]]
    elif name.startswith("late-"):
        extra = dict(waiting=True, aborted=True, transportAborted=True)
        early = name == "late-early-success" and row["business"] == [-30000, 0, 29999]
        reads = limits = [-30000, 0, 29999 if early else 30000]
        pending = reads if name.startswith("late-pending") else [-30000, reads[-1]]
        samples = [
            [-30000, 1, False],
            [200, 1, True],
            [29999, 3 if early else 1, not early],
            [30000, 3, False],
            [30100, 3, False],
        ]
    else:
        require(name == "success", "Unexpected case")
    expected = dict(
        name=name, business=reads, h064=limits, h070=pending, samples=samples, unexpected=0, **extra
    )
    exact(row, expected, "Changed source control or missing measurement")
    if reads[-1] - reads[-2] < 30000:
        reasons.append("new-read-before-30s")
    return dict(row, failed=reasons)


def measurements(rows):
    return [source(row, name) for row, name in zip(rows, NAMES, strict=True)]


def browser(row, second):
    version = row["browser"]
    require(re.fullmatch(r"\d+(?:\.\d+)+", version), "Invalid browser")
    common = dict(
        stage="complete",
        browser=version,
        pageErrors=0,
        sameEpoch=True,
        commands=0,
        draft=True,
        close=row["close"],
    )
    if second:
        first, next_socket = row["sockets"]
        start, retry = row["routes"]
        first_page, next_page = row["events"]
        begin, abort, end = first_page["started"], first_page["aborted"], next_page["started"]
        ordered = [first, start, row["close"], next_socket, row["subscribed"]]
        require(type(retry) is int and retry > row["close"], "Unexpected read before disconnection")
        require(0 < begin < abort < end, "Missing in-page abort")
        expected = dict(
            common,
            sockets=[first, next_socket],
            routes=[start, retry],
            subscribed=row["subscribed"],
            replaced=True,
            events=[dict(started=begin, get=True, aborted=abort), dict(started=end, get=True)],
        )
        gap = end - begin
    else:
        start, retry = [event[0] for event in row["requests"]]
        failed = row["failed"][0][1]
        ordered = [start, row["close"], failed, retry, row["received"]]
        expected = dict(
            common,
            requests=[[start, True, False], [retry, True, False]],
            failed=[[0, failed]],
            received=row["received"],
            responseIndex=1,
            status=200,
        )
        gap = retry - start
    exact(row, expected, "Missing cancellation, changed route, user outcome or extra data")
    require(
        all(type(t) is int and t >= 0 for t in ordered + ([begin, abort, end] if second else []))
        and ordered == sorted(ordered)
        and gap > 0,
        "Review changed event order or elapsed time",
    )
    return dict(observed=row, elapsedMs=gap, failed=["new-read-before-30s"] if gap < 30000 else [])


def report(matrix, primary, supplement):
    pins, _, _, info = base.sources(matrix)
    inputs = dict(
        batch=base.ID,
        group="A",
        main=pins["main"],
        web=info["frontendSha256"],
        run=info["run"],
        runner=digest(Path(base.__file__)),
    )
    attempts = {}
    for key, fixture in (base.CASES | resume.JOBS).items():
        folder = (supplement if key == "resume" else primary) / key
        record = json.loads((folder / "run.json").read_bytes(), object_pairs_hook=unique)
        hashes = base.verify(folder / "src/frontend", pins["main"], inputs["web"])
        require(
            re.fullmatch("[a-f0-9]{32}", record["attempt"])
            and re.fullmatch(r"v\d+\.\d+\.\d+", record["node"]),
            "Invalid runtime or attempt",
        )
        if not attempts:
            inputs.update(source=hashes, node=record["node"])
        exact(inputs["source"], hashes, "Mixed source")
        log, errors = folder / "events.jsonl", folder / "private.log"
        require(not errors.read_bytes(), "Review private error log")
        identity = dict(
            case=key,
            attempt=record["attempt"],
            fixture=digest(Path(base.__file__).with_name(fixture)),
            output=digest(log),
            errors=digest(errors),
            exit=0,
        )
        exact(record, dict(inputs, **identity), "Mixed receipts")
        rows = [json.loads(line, object_pairs_hook=unique) for line in log.read_text().splitlines()]
        if key == "source":
            attempts[key] = dict(identity, cases=measurements(rows))
        else:
            (row,) = rows
            attempts[key] = dict(identity, **browser(row, key == "resume"))
    require(len({v["attempt"] for v in attempts.values()}) == 3, "Reused attempts")
    require(
        attempts["browser"]["observed"]["browser"] == attempts["resume"]["observed"]["browser"],
        "Mixed browser",
    )
    failed = sum(bool(x["failed"]) for x in attempts["source"]["cases"])
    controls = sum(bool(attempts[k]["failed"]) for k in ("browser", "resume"))
    return dict(
        inputs=inputs,
        attempts=attempts,
        sourceCases=len(NAMES),
        sourceFailed=failed,
        chromiumFailed=controls,
        exit=int(bool(failed or controls)),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("primary", type=Path)
    cli.add_argument("supplement", type=Path)
    cli.add_argument("--export", action="store_true")
    args = cli.parse_args()
    result = report(args.matrix.resolve(strict=True), args.primary, args.supplement)
    if args.export:
        with DOC.open("x") as stream:
            print(json.dumps(result, indent=2, ensure_ascii=False), file=stream)
    else:
        exact(json.loads(DOC.read_bytes(), object_pairs_hook=unique), result, "Changed public report")
    print("source failures", result["sourceFailed"], "browser failures", result["chromiumFailed"])
    raise SystemExit(result["exit"])
