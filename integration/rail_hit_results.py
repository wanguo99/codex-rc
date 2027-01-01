"""Export geometry only when matched to the fixed A Web and the complete original rail run."""

import argparse
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins, require
import rail_hit_review as driver
from rail_hit_review import focus, save
from scripts.build.common import digest
from verify_matrix import checked


def point(row, check):
    flags = {"active", "inert", "disabled", "inside", "hit", "found", "focused"}
    require(
        set(row) == flags | {"id", "viewport", "clip", "rect"} and all(type(row[k]) is bool for k in flags),
        "Unknown observation",
    )

    def coordinates(items, size):
        return len(items) == size and all(type(x) in (float, int) and isfinite(x) for x in items)

    require(
        row["viewport"] == [1025, 300]
        and coordinates(row["rect"], 4)
        and all(coordinates(v, 5) for v in row["clip"]),
        "Changed viewport or clip",
    )
    x, y, w, h = row["rect"]
    inside = 0 <= x + w / 2 < 1025 and 0 <= y + h / 2 < 300
    require(
        row["inside"] == inside
        and (not row["found"] or inside)
        and (not row["hit"] or row["found"])
        and row["active"] == check["targetActive"]
        and row["focused"]
        == (row["active"] and not row["disabled"] and not row["inert"] and w > 0 and h > 0 and row["hit"]),
        "Inconsistent hit or focus",
    )


def parse(engine, log, code):
    # The diagnostic inserts 14 lines before the original aggregate assertion.
    anchor = f"{focus.RAIL}:182:"
    require(code == 1 and log.count(anchor) == 1 and f"{focus.RAIL}:168:" not in log, "Unexpected rail stop")
    data = focus.parse("rail", engine, log.replace(anchor, f"{focus.RAIL}:168:"), code)
    probes = [json.loads(line[6:]) for line in log.splitlines() if line.startswith("POINT ")]
    require([r["id"] for r in probes] == ["W24-596.short", "W03-128.short"], "Missing or extra hit")
    for row in probes:
        key = row["id"]
        point(row, data["observations"][key])
        require(row["focused"] == (key not in data["lost"]), "Conflicting focus result")
    return dict(version=data["version"], count=len(data["ids"]), lost=data["lost"], points=probes)


def report(batch, folder):
    matrix = checked(ROOT / f"docs/acceptance/{batch}/matrix.json")
    proof = matrix["groups"]["A"]
    pin = read_pins(ROOT / f"integration/batches/{batch}.json")[FE]
    raw = git(ROOT, "show", f"{pin}:rust-frontend/tests/{focus.RAIL}")
    require(sha256(raw).hexdigest() == focus.HISTORICAL[focus.RAIL], "Changed rail input")
    probe = sha256(driver.instrument(raw.decode()).encode()).hexdigest()
    jobs = [(e, e, probe) for e in focus.ENGINES]
    if batch == "019":
        with TemporaryDirectory() as tmp:
            jobs.extend(
                (label, e, digest(Path(tmp) / script)) for label, e, script in save.scenarios(Path(tmp))
            )
    rows = []
    for (job, engine, script), raw in zip(
        jobs, (folder / "runs.jsonl").read_text().splitlines(), strict=True
    ):
        row = json.loads(raw)
        code = row["exit"]
        path = folder / f"{job}.log"
        require(
            type(code) is int
            and row == dict(engine=engine, exit=code, script=script, run=proof["run"], log=digest(path)),
            "Mixed inputs",
        )
        log = path.read_text()
        result = parse(engine, log, code) if job == engine else save.analyze(job, engine, log, code)
        rows.append(dict(row, job=job, result=result))
    return dict(batch=matrix["batch"], web=proof["frontendSha256"], group="A", cases=rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("first", type=Path)
    cli.add_argument("second", type=Path)
    args = cli.parse_args()
    print(json.dumps({"018": report("018", args.first), "019": report("019", args.second)}, indent=2))
