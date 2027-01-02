"""Compare the 022 and 023 D programs with one reviewed fixture and separate databases."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from batch import ROOT, require
from candidate_controls import bound
import decision_service_results as reader
import decision_services
from evidence import checked_group, context
import integrity_022 as base
import receipt_023 as current
from scripts.build.common import digest

CASE = "batch_restart_023_probe"
CASES = {CASE: "INT-042"}
ROWS = ("confirmed", "awaiting_confirmation", "unknown")


def pins_for(batch):
    require(batch in ("022", "023"), "Wrong D candidate")
    return base.fixed(batch) if batch == "022" else current.fixed(batch)


def prepare(folder, group, pins):
    old = base.fixed("022")
    require(pins in (old, current.fixed("023")) and group == "D", "Expected D")
    files = base.prepare(folder, group, old)
    probe = Path(__file__).with_name(CASE + ".py")
    shutil.copyfile(probe, folder / probe.name)
    return files | {probe.name: digest(probe)}


def observe(raw, group, case):
    require(group == "D" and case == CASE, "Wrong D probe")
    lines = raw.decode("ascii").splitlines()
    require(
        len(lines) == 4
        and re.fullmatch(
            "PASS: [1-9][0-9]* v2 HTTP operations validated against the reference route models", lines[-1]
        ),
        "Incomplete backup probe",
    )
    records = []
    for line, name in zip(lines[:-1], ROWS, strict=True):
        require(line.startswith("RC023 "), "Unexpected output")
        r = json.loads(line[6:])
        require(
            len(r) == 12 and r[0] == name and all(r[k] in ROWS for k in (1, 2)) and r[6] in (*ROWS, None),
            "Unexpected state",
        )
        require(
            all(type(r[k]) is bool for k in (3, 5)) and all(type(r[k]) is int for k in (4, 7, 8, 9, 10, 11)),
            "Bad counter",
        )
        records.append(r)
    return records


def conforms(case, group, rows):
    require(group == "D" and case == CASE, "Wrong slot")
    return rows == [
        [name, name, name, True, 404 if i == 1 else 200, i != 1, None if i == 1 else name, 1, 2, 1, 0, 0]
        for i, name in enumerate(ROWS)
    ]


def verify(batch, matrix, folder):
    pins = pins_for(batch)
    frame = context(matrix, pins)
    _, proof = checked_group(matrix, frame, "D")
    data = reader.load(folder / "result.json")
    require(len(data["rows"]) == 1 and re.fullmatch("[a-f0-9]{32}", data["attempt"]), "Invalid execution")
    source = reader.load(ROOT / f"docs/acceptance/{batch}/matrix.json")
    require(source["groups"]["D"] == proof and frame[0]["batch"] == source["batch"], "Wrong public D proof")
    raw = (folder / ("D-" + CASE) / "D.out").read_bytes()
    err = (folder / ("D-" + CASE) / "D.err").read_bytes()
    observations = observe(raw, "D", CASE)
    ok = conforms(CASE, "D", observations)
    with TemporaryDirectory() as tmp:
        fixture = prepare(Path(tmp) / "trial", "D", pins)
    row = data["rows"][0]
    require(type(row["ms"]) is int and row["ms"] > 0, "Invalid duration")
    expected = dict(
        batch=source["batch"],
        pins=pins,
        driver=digest(Path(__file__)),
        attempt=data["attempt"],
        rows=[
            dict(
                case=CASE,
                group="D",
                issue="INT-042",
                run=proof["run"],
                binary=proof["binarySha256"],
                web=proof["frontendSha256"],
                fixtures=fixture,
                exit=0,
                stderr=sha256(b"").hexdigest(),
                stdout=sha256(raw).hexdigest(),
                ms=row["ms"],
                observed=observations,
                state="passed" if ok else "difference",
            )
        ],
    )
    require(
        not err and json.dumps(data, sort_keys=True) == json.dumps(expected, sort_keys=True),
        "Incorrect D verdict",
    )
    return data, ok


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("batch", choices=("022", "023"))
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--read", action="store_true")
    cli.add_argument("--export", action="store_true")
    a = cli.parse_args()
    m = a.matrix.resolve(strict=True)
    if a.read:
        data, passed = verify(a.batch, m, a.folder)
        current.output(current.DOC / ("restart-" + a.batch + ".json"), data, a.export)
        print(data["rows"][0]["observed"])
        raise SystemExit(int(not passed))
    spec = base.PINS["022"][:2] if a.batch == "022" else (current.LOCK, current.ID)
    job = bound(
        decision_services.run,
        PINS={a.batch: (*spec, "D")},
        CASES=CASES,
        prepare=prepare,
        fixed=pins_for,
        observations=observe,
        conforms=conforms,
        __file__=__file__,
    )
    raise SystemExit(job(a.batch, m, a.folder.absolute()))
