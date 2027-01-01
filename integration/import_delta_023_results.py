"""Bind the original 023 D attempts, including the timeout, to the three new fixture runs."""

from argparse import ArgumentParser
import json
from pathlib import Path
from types import SimpleNamespace

from batch import BE, require
from candidate_controls import bound
from decision_service_results import load
from evidence import checked_group, context
import import_023_results as report
import import_delta_023 as delta
from scripts.build.common import digest

BASE = delta.base
PRIOR = report.PUBLIC.with_name("import.json")
READ = bound(
    report.read,
    probe=SimpleNamespace(**(vars(BASE) | dict(REGISTER=delta.REGISTER))),
    diagnostic=delta,
)


def history():
    pins, ids = delta.scope()
    matrix = load(report.PUBLIC)
    prior = load(PRIOR)
    require(
        prior["batch"] == matrix["batch"] == BASE.BATCH
        and prior["group"] == "D"
        and prior["partial"] is matrix["partial"] is True
        and prior["matrix"] == digest(report.PUBLIC)
        and prior["pins"] == pins
        and prior["fixture"] == BASE.VERIFY
        and prior["verifier"] == BASE.VERIFIER,
        "Different 023 baseline",
    )
    d = matrix["groups"]["D"]
    for key, field in (("binary", "binarySha256"), ("web", "frontendSha256"), ("run", "run")):
        report.exact(prior[key], d[field])
    selected = {}
    for name in delta.PRIOR.values():
        (row,) = [r for r in prior["rows"] if r["mode"] == name]
        require(row["case"] == "temporary_check", "Unexpected prior case")
        report.exact(row["exit"], int(name == "exhausted"))
        report.exact(row["service"]["events"], report.EXPECTED.get(name, []))
        if name == "exhausted":
            report.exact(row["service"]["failure"]["point"], "restartWorkspace")
        selected[name] = dict(attempt=row["attempt"], exit=row["exit"], log=row["service"]["log"], mode=name)
    return pins, ids, d, selected


def archive(matrix, root):
    pins, ids, d, selected = history()
    source = context(matrix, pins)
    require(source[0]["batch"] == BASE.BATCH, "Wrong batch")
    target, proof = checked_group(matrix, source, "D")
    report.exact(proof, d)
    report.exact(sorted(p.name for p in root.iterdir()), sorted(delta.JOBS))
    rows = []
    for case, descriptor in delta.JOBS.items():
        directory = root / case
        delta.verify_lab(directory / "lab")
        row = READ(directory, case, descriptor, pins, ids, target, proof)
        rows.append(dict(row, previous=selected[delta.PRIOR[case]]))
    require(
        len({r["attempt"] for r in rows + list(selected.values())}) == 6,
        "Previous or duplicate attempt",
    )
    return dict(
        batch=BASE.BATCH,
        partial=True,
        group="D",
        pins=pins,
        run=d["run"],
        binary=d["binarySha256"],
        web=d["frontendSha256"],
        matrix=digest(report.PUBLIC),
        prior=digest(PRIOR),
        parent=pins[BE],
        testCommit=delta.TEST_COMMIT,
        importedFile=BASE.FILE,
        fixture=delta.FIXTURE,
        retained=sorted((*delta.OTHER, *delta.WAIT)),
        verifier=BASE.VERIFIER,
        rows=rows,
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("matrix", "directory", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    result = archive(args.matrix.absolute(), args.directory.absolute())
    with args.output.open("x") as stream:
        print(json.dumps(result, indent=2), file=stream)
    raise SystemExit(int(any(record["exit"] for record in result["rows"])))
