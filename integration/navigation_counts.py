"""019 offline only. Contrast page-wide failure counts with individually matched API events."""

from argparse import ArgumentParser
from collections import Counter
from itertools import product
import json
from pathlib import Path

from batch import read_pins, require
from message_states import unique
from order_023_seen_results import read
from preflight_probe_report import exact
from quota_navigation_results import ARCHIVE, nav
from receipt_023 import DOC, output
import replay_evidence
import replay_trace
from scripts.build.common import digest

ATTEMPT = "3970cbacf57041baa32e903a419eb49f"
CASES = ("nav-cancel", "nav-body", "nav-fast", "nav-cut", "nav-disconnect")


def counts(report, records):
    """An unmatched count never supplies a terminal event to any individual request."""
    cancelled, failed = (report["events"][k] for k in ("requestCancelled", "requestFailed"))
    nav204 = report["timing"]["cancelled"]
    require(
        all(type(n) is int and n >= 0 for n in (cancelled, failed, nav204)) and nav204 <= 1,
        "Invalid counters",
    )
    calls = {}
    failures = []
    for ts, device, kind, *values in replay_trace.check(records):
        require(device == 1, "Unexpected secondary device")
        if kind == "request":
            calls[values[0]] = dict(id=values[0], route=values[1], start=ts)
        elif kind == "response":
            calls[values[0]].update(headers=ts, status=values[1])
        elif kind == "failed":
            calls[values[0]].update(failed=ts)
            failures.append(values[0])
    (ack,) = (r for r in calls.values() if r["route"] == "H096")
    require(
        ack.get("status") == 200 and "failed" not in ack, "Expected H096 response headers without a failure"
    )
    return dict(
        sent204=nav204,
        pageCancelled=cancelled,
        pageFailed=failed,
        apiFailed=failures,
        difference=cancelled + failed - len(failures),
        noResponseOrFailure=[
            [r["id"], r["route"]] for r in calls.values() if "headers" not in r and "failed" not in r
        ],
        ack=ack["headers"],
        controlsAfterAck=[r for r in calls.values() if r["route"] == "H086" and r["start"] > ack["headers"]],
    )


def report(root):
    folder = root / "navigation"
    original = ARCHIVE / "supplement"
    files = replay_evidence.render(read_pins(nav.PINS), root / "matrix", [folder])
    run = json.loads(files["runs.json"], object_pairs_hook=unique)
    saved = read(original / "runs.json")
    expected = dict(
        saved,
        groups={g: saved["groups"][g] for g in "AB"},
        attempts={"navigation": saved["attempts"]["navigation"]},
    )
    exact(run, expected, "Wrong 019 batch, source or attempt")
    require(
        run["batch"] == nav.BATCH and run["attempts"]["navigation"]["attempt"] == ATTEMPT, "Wrong navigation"
    )
    archive = [
        json.loads(line, object_pairs_hook=unique)
        for line in (original / "paired.jsonl").read_bytes().splitlines()
    ]
    rows = [json.loads(line, object_pairs_hook=unique) for line in files["paired.jsonl"].splitlines()]
    exact(rows, [r for r in archive if r["attempt"] == ATTEMPT], "Changed original observations")
    cases = [r for r in rows if r["case"] != "clients"]
    keys = [(r["group"], r["case"], r["engine"], r["view"]) for r in cases]
    exact(keys, list(product("AB", CASES, ["firefox"], ["desktop", "touch"])), "Wrong input order")
    data = []
    for key, row in zip(keys, cases, strict=True):
        stem = folder / "private" / "-".join(key)
        raw, trace = stem.with_suffix(".out"), stem.with_suffix(".trace")
        require(
            digest(raw) == row["raw"] and digest(trace) == row["trace"], "Different original report or trace"
        )
        data.append(
            dict(
                profile=stem.name,
                state=row["state"],
                raw=row["raw"],
                trace=row["trace"],
                **counts(read(raw), read(trace)),
            )
        )
    pairs = Counter((r["sent204"], r["difference"]) for r in data)
    return dict(
        batch=nav.BATCH,
        attempt=ATTEMPT,
        observed=[[sent, delta, n] for (sent, delta), n in sorted(pairs.items())],
        rows=data,
    )


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument(
        "root", type=Path, help="019 root containing the frozen matrix and original navigation directory"
    )
    cli.add_argument("--export", action="store_true")
    args = cli.parse_args()
    output(DOC / "navigation-counts.json", report(args.root.resolve(strict=True)), args.export)
