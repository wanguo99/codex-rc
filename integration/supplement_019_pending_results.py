"""Re-read only bounded H091 fields. Preserve the exact first attempt and its failed selector."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import ROOT, read_pins, require
from candidate_controls import bound
from message_states import unique
from scripts.build.common import digest
import supplement_019_pending as probe

FIRST = (
    "0f2d90eda4957ea44dd00061c4be30b53a33142358f3c4bb435d09114e98d0ca",
    "6cf65a823033397274d7f65df69895a9ba0205d112c51ddbf27ddde586dcfe7a",
)
FIRST_CONTROL = "f4e55eb540db993fdfa22d9872784cc7dbf9143436726ce75a2ed5eccafd6928"


def first_check(row):
    """Only the frozen pre-visibility 404 control reached the final checks in both views."""
    return (
        row["status"] == 404
        and row["step"] == "complete"
        and row["snapshot"]
        == dict(
            cards=0,
            row=0,
            history=0,
            inputs=0,
            choices=0,
            ready=0,
            warning=True,
            draft=False,
            selected=False,
            locator=False,
        )
        and row["draftRestored"]
        and row["westDraft"]
        and not row["actions"]
        and not row["errors"]
        and set(row["pending"]) == {200}
        and row["failed"] < row["recovered"]
        and [row["failed"], 404] in row["reads"]
        and [row["recovered"], 200] in row["reads"]
    )


def collect(folder, matrix, pins):
    path = folder / "run.json"
    ledger = folder / "attempts.jsonl"
    source, journal = digest(path), digest(ledger)
    first = (source, journal) == FIRST
    run = json.loads(path.read_bytes(), object_pairs_hook=unique)
    proofs = {g: {k: matrix["groups"][g][k] for k in ("frontendSha256", "binarySha256", "run")} for g in "AB"}
    require(
        run["groups"] == proofs and run["batch"] == matrix["batch"] and run["pins"] == pins, "Wrong candidate"
    )
    require(first or run["runner"] == digest(Path(probe.__file__)), "Check driver provenance")
    require(re.fullmatch("[a-f0-9]{32}", run["attempt"]) and run["phase"] == "complete", "Invalid run")
    engines = list(dict.fromkeys(row[2] for row in run["inputs"]))
    keys = probe.inputs(engines)
    require(run["inputs"] == list(map(list, keys)), "Changed or missing inputs")
    rows = iter(json.loads(line, object_pairs_hook=unique) for line in ledger.read_bytes().splitlines())
    control = FIRST_CONTROL if first else sha256(probe.scripts()["control"]).hexdigest()
    parse = bound(probe.parse, matches=first_check) if first else probe.parse
    result = []
    for key in keys:
        group, name, engine, view = key
        label = dict(group=group, case=name, engine=engine, view=view)
        base = dict(label, attempt=run["attempt"], phase="probe")
        require(next(rows, None) == dict(base, state="started"), "Missing start")
        row = next(rows, {})
        code = row.get("exit")
        require(type(code) is int, "Invalid exit")
        log = folder / ("-".join(key) + ".log")
        text = log.read_text()
        fields = dict(exit=code, log=digest(log), script=probe.SHA if name == "original" else control)
        fields.update(parse(name, text, code))
        require(row == dict(base, **fields), "Changed raw summary")
        if code:
            fields["lines"] = [
                int(n) for n in re.findall(r"h091-(?:original|control)\.mjs:(\d+):\d+\)", text)
            ]
        result.append(dict(label, **fields))
    require(next(rows, None) is None, "Extra input")
    state = "finished" if all(r["state"] == "passed" for r in result) else "failed"
    require(state == run["state"], "Changed verdict")
    return dict(
        attempt=run["attempt"], runner=run["runner"], journal=journal, source=source, state=state, rows=result
    )


def export(folders):
    require(digest(probe.web.PINS) == probe.web.PINS_SHA, "Changed candidate")
    pins = read_pins(probe.web.PINS)
    matrix = json.loads((ROOT / "docs/acceptance/019/matrix.json").read_bytes())
    require({k: v["commit"] for k, v in matrix["branches"].items()} == pins, "Changed source")
    attempts = [collect(folder, matrix, pins) for folder in folders]
    require(attempts and len(attempts) == len({v["attempt"] for v in attempts}), "Duplicate attempt")
    groups = {g: {k: matrix["groups"][g][k] for k in ("frontendSha256", "run")} for g in "AB"}
    return dict(batch=matrix["batch"], pins=pins, groups=groups, attempts=attempts)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("output", type=Path)
    cli.add_argument("folders", nargs="+", type=Path)
    args = cli.parse_args()
    report = export(args.folders)
    with args.output.open("x") as output:
        output.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
