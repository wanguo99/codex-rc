"""Recheck INT-010 against each original TAP log and the frozen B build before exporting."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import FE, ROOT, git, read_pins, require
from message_states import unique
from scripts.build.common import digest
import supplement_018_delivery as probe


def collect(folder, pins, matrix):
    source = folder / "run.json"
    ledger = folder / "attempts.jsonl"
    run = json.loads(source.read_bytes(), object_pairs_hook=unique)
    rows = iter(json.loads(line, object_pairs_hook=unique) for line in ledger.read_bytes().splitlines())
    proof = matrix["groups"]["B"]
    keys = [["B", name, engine, "fixture"] for engine in probe.ENGINES for name in probe.SUITES]
    require(
        run["pins"] == pins
        and run["batch"] == matrix["batch"]
        and run["inputs"] == keys
        and run["groups"] == {"B": {k: proof[k] for k in ("run", "binarySha256", "frontendSha256")}}
        and run["runner"] == digest(Path(probe.__file__))
        and re.fullmatch("[0-9a-f]{32}", run["attempt"]),
        "Wrong delivery attempt",
    )
    original = git(ROOT, "show", pins[FE] + ":rust-" + probe.FIXTURE)
    require(sha256(original).hexdigest() == probe.SHA, "Wrong 018 input")
    scripts = dict(original=probe.SHA, observe=sha256(probe.observe(original.decode()).encode()).hexdigest())
    outputs = []
    prepare_error = (
        run["phase"] == "prepare"
        and run["state"] == "failed"
        and run.get("exception") == "CalledProcessError"
    )
    for g, name, engine, view in keys:
        match = dict(group=g, case=name, engine=engine, view=view, attempt=run["attempt"])
        if prepare_error:
            require(next(rows, None) == dict(match, state="not-run", phase="prepare"), "Unexpected execution")
            outputs.append(dict(case=name, engine=engine, state="not-run"))
            continue
        require(next(rows, None) == dict(match, state="started", phase="probe"), "Missing start")
        row = next(rows, {})
        code = row.get("exit")
        require(type(code) is int, "Missing exit")
        log = folder / (engine + "-" + name + ".log")
        fields = dict(exit=code, log=digest(log), script=scripts[name])
        try:
            fields.update(probe.parse(name, log.read_text(), code))
            state = "failed" if code else "passed"
        except (ValueError, TypeError, KeyError, IndexError):
            state = "invalid-report"
        require(row == dict(match, state=state, phase="probe", **fields), "Changed TAP verdict")
        outputs.append(dict(case=name, engine=engine, state=state, **fields))
    require(next(rows, None) is None, "Extra input")
    state = "finished" if all(r["state"] == "passed" for r in outputs) else "failed"
    require(run["state"] == state and (prepare_error or run["phase"] == "complete"), "Wrong summary")
    return dict(
        attempt=run["attempt"],
        phase=run["phase"],
        state=state,
        source=digest(source),
        journal=digest(ledger),
        rows=outputs,
    )


def export(folders):
    require(digest(probe.PINS) == probe.PINS_SHA, "Wrong 018 pins")
    pins = read_pins(probe.PINS)
    matrix = json.loads((ROOT / "docs/acceptance/018/matrix.json").read_bytes())
    require({k: v["commit"] for k, v in matrix["branches"].items()} == pins, "Wrong source")
    attempts = [collect(folder, pins, matrix) for folder in folders]
    require(attempts and len({a["attempt"] for a in attempts}) == len(attempts), "Repeated input")
    group = matrix["groups"]["B"]
    return dict(
        batch=matrix["batch"],
        group="B",
        run=group["run"],
        web=group["frontendSha256"],
        frontend=pins[FE],
        driver=digest(Path(probe.__file__)),
        attempts=attempts,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("output", type=Path)
    parser.add_argument("folders", type=Path, nargs="+")
    args = parser.parse_args()
    report = export(args.folders)
    with args.output.open("x") as out:
        out.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
