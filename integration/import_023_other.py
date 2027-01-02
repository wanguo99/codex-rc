"""Run and independently verify the 11 remaining short, unmodified 023 D import inputs.

Use 'run MATRIX NEW_PRIVATE_DIRECTORY', 'archive MATRIX DIRECTORY NEW_JSON'
and 'check' for an offline check of both published records.
"""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from batch import BE, ROOT, git, require
from candidate_controls import bound
from decision_service_results import load
from evidence import checked_group, context
import import_023 as base
import import_023_results as report
from scripts.build.common import digest

FIRST = report.PUBLIC.with_name("import.json")
PUBLIC = report.PUBLIC.with_name("import-other.json")
OTHER = (
    "retired",
    "switched",
    "legacy",
    "explicit_legacy",
    "enabled",
    "key",
    "identity",
    "pin",
    "stop",
    "forgot",
    "replaced",
)
JOBS = {name: (name, None) for name in OTHER}
REGISTER = bound(base.previous.register, CASES=OTHER)
ATTEMPT = bound(base.attempt, REGISTER=REGISTER, __file__=__file__)
RUN = bound(base.run, CASES=OTHER, attempt=ATTEMPT)
SELF = SimpleNamespace(**(vars(base) | dict(REGISTER=REGISTER, __file__=__file__)))


def scope():
    pins, ids = base.reviewed()
    source = git(ROOT, "show", pins[BE] + ":" + base.FILE).decode()
    start = source.index("UNPROVEN = ")
    declarations = source[start : source.index("def prepare_checks(", start)]
    # Only read the constant tuples from the already digest-checked fixture.
    import ast

    cases = {}
    for node in ast.parse(declarations).body:
        require(isinstance(node, ast.Assign) and isinstance(node.value, ast.Tuple), "Review input names")
        values = []
        for item in node.value.elts:
            if isinstance(item, ast.Starred):
                values.extend(cases[item.value.id])
            else:
                values.append(ast.literal_eval(item))
        cases[node.targets[0].id] = tuple(values)
    require(
        len(cases["CASES"]) == len(set(cases["CASES"])) == 21
        and tuple(k for k in cases["CASES"] if k not in base.CASES) == OTHER,
        "Review newly added input",
    )
    first = load(FIRST)
    matrix = load(report.PUBLIC)
    d = matrix["groups"]["D"]
    report.exact(first["pins"], pins)
    require(
        first["batch"] == matrix["batch"] == base.BATCH
        and first["matrix"] == digest(report.PUBLIC)
        and first["partial"] is matrix["partial"] is True
        and first["group"] == "D"
        and first["run"] == d["run"]
        and first["web"] == d["frontendSha256"]
        and first["binary"] == d["binarySha256"]
        and first["fixture"] == base.VERIFY
        and first["verifier"] == base.VERIFIER,
        "Different first run",
    )
    primary = [r for r in first["rows"] if r["diagnostic"] is False]
    report.exact([r["case"] for r in primary], list(base.CASES))
    require(
        all(r["fixture"] == base.VERIFY and r["exit"] == 0 for r in primary)
        and len(first["rows"]) == len({r["attempt"] for r in first["rows"]}) == 15,
        "Review initial results",
    )
    return pins, ids, first, d


def verify_case(log, mode, case, status, codes):
    require(mode == case and mode in OTHER, "Unexpected input")
    if status:
        return report.verify_case(log, mode, case, status, codes)
    exact = report.exact
    exact(report.observed(log, mode), [])
    markers = [line for line in log.splitlines() if line.startswith("PASS import recovery ")]
    exact(markers, ["PASS import recovery " + case])
    for op in ("H020", "H027", "H079"):
        require([op, "rust", "checked", 200] in codes, "Missing session or connection status")
    reconnect = case in ("retired", "switched", "legacy", "explicit_legacy")
    expected = [["H075", "rust", "checked", 202]] if reconnect else []
    exact([row for row in codes if row[:2] == ["H075", "rust"]], expected)
    if case in ("stop", "replaced"):
        require(["H063", "python", "checked", 200] in codes, "Missing source disconnect")
    return dict(events=[], cases=[case], statuses=codes)


READ = bound(report.read, probe=SELF, verify_case=verify_case)


def archive(matrix, directory):
    pins, ids, first, d = scope()
    src = context(matrix, pins)
    require(src[0]["batch"] == base.BATCH, "Wrong matrix")
    target, proof = checked_group(matrix, src, "D")
    report.exact(proof, d)
    report.exact(sorted(p.name for p in directory.iterdir()), sorted(OTHER))
    rows = [READ(directory / k, k, desc, pins, ids, target, proof) for k, desc in JOBS.items()]
    return dict(
        **{key: value for key, value in first.items() if key != "rows"},
        prior=digest(FIRST),
        rows=rows,
    )


def check(data):
    _, _, first, _ = scope()
    report.exact(
        {k: v for k, v in data.items() if k != "rows"},
        dict(**{k: v for k, v in first.items() if k != "rows"}, prior=digest(FIRST)),
    )
    rows = data["rows"]
    report.exact([row["case"] for row in rows], list(OTHER))
    require(len({r["attempt"] for r in first["rows"] + rows}) == 26, "Duplicate attempt")
    for row in rows:
        case = row["case"]
        result = row["service"]
        require(
            row["entry"] == row["runner"] == digest(Path(__file__))
            and row["diagnostic"] is False
            and row["fixture"] == base.VERIFY
            and row["verifier"] == base.VERIFIER
            and row["case"] == row["mode"]
            and row["batch"] == base.BATCH
            and row["group"] == "D"
            and row["selector"] == sha256(REGISTER(case).encode()).hexdigest()
            and row["exit"] == result["exit"],
            "Wrong input binding",
        )
        if row["exit"]:
            require(result["failure"] and not result["cases"] and not result["statuses"], "Missing failure")
        else:
            transcript = "\n".join("PASS import recovery " + name for name in result["cases"])
            verify_case(transcript, case, case, 0, result["statuses"])
            require(result["samples"] == len(result["statuses"]) and result["capture"], "Wrong capture")
    return int(any(row["exit"] for row in rows))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    variants = cli.add_subparsers(dest="mode", required=True)
    run = variants.add_parser("run")
    export = variants.add_parser("archive")
    variants.add_parser("check")
    for cmd in (run, export):
        cmd.add_argument("matrix", type=Path)
        cmd.add_argument("output", type=Path)
    run.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    export.add_argument("file", type=Path)
    args = cli.parse_args()
    if args.mode == "run":
        scope()
        raise SystemExit(RUN(args, JOBS, __file__))
    if args.mode == "archive":
        data = archive(args.matrix.absolute(), args.output.absolute())
        status = check(data)
        with args.file.open("x") as stream:
            print(json.dumps(data, indent=2), file=stream)
        raise SystemExit(status)
    raise SystemExit(check(load(PUBLIC)))
