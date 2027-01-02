"""018 H091 and H092. Observe just the quarantined interaction in the original two-device run."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import require
from candidate_controls import bound
from scripts.build.common import digest
import service_018 as service
from timing_review import change

ORIGINAL = "97c9c4ffbdb062e088372932b5a5f120f9961db267845702acac1e581aa65c14"
SCRIPT = "scripts/test_rust_pending_revisions.py"
GUARD = '    check(len(h.responses) == count, "delivery despite quarantine")'


def driver(raw):
    require(sha256(raw).hexdigest() == ORIGINAL, "Review original quarantine fixture")
    source = change(
        raw.decode(),
        GUARD,
        GUARD
        + """
    print("INT held", unavailable.status_code, rejected.status_code, len(h.responses)-count, flush=True)""",
    )
    return source


def observe(raw):
    events = re.findall(r"^INT held (\d{3}) (\d{3}) (\d+)$", raw, re.M)
    require(len(events) == 2, "Both sides must observe the quarantined read")
    sides = {}
    for side, fields in zip(("Python", "Rust"), events, strict=True):
        read, submit, replies = map(int, fields)
        require(400 <= read <= 599 and 100 <= submit <= 599 and replies == 0, "Review quarantine status")
        sides[side] = dict(H091=read, H092=submit, nativeReplies=replies)
    return sides


def run(args):
    args.suite = ["pending_revisions"]

    def stage(*opts):
        lab = service.stage(*opts)
        file = lab / SCRIPT
        file.write_text(driver(file.read_bytes()))
        return lab

    launch = bound(service.run, execute=bound(service.execute, stage=stage))
    code = launch(args)
    d = args.output
    result = json.loads((d / "service.json").read_bytes())
    log = d / "captures/pending_revisions.log"
    outcomes = observe(log.read_text()) if not code else {}
    if outcomes:
        lines = log.read_text().splitlines()
        require(
            [line for line in lines if line.startswith("PASS ")]
            == [f"PASS {side} pending revisions and two-device receipts" for side in outcomes],
            "Different service order",
        )
        for name, values in outcomes.items():
            for op in ("H091", "H092"):
                codes = result["results"]["http"][op][name.lower()]
                require(
                    any(str(values[op]) in labels for labels in codes.values()), "Unbound HTTP observation"
                )
    match = bool(outcomes) and outcomes["Python"] == outcomes["Rust"]
    row = {k: v for k, v in result.items() if k not in ("results", "suites")}
    row.update(
        observations=outcomes,
        matched=match,
        fixture=ORIGINAL,
        detail=digest(log),
        client=digest(d / "lab" / SCRIPT),
        probe=digest(Path(__file__)),
    )
    with (d / "held.json").open("x") as stream:
        print(json.dumps(row, separators=(",", ":")), file=stream)
    print(args.pair, outcomes)
    return int(not match)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pair", required=True, choices=("C", "D"))
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
