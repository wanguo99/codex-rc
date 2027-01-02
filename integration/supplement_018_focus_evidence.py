"""Re-read the original focus logs and export typed observations, including nonzero exits."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, read_pins, require
from scripts.build.common import digest
import supplement_018_focus as focus
import supplement_018_focus_save as save
from verify_matrix import checked


def historical():
    identity = read_pins(ROOT / "integration/batches/010.json")[FE]
    raw = {}
    for name, checksum in focus.HISTORICAL.items():
        content = git(ROOT, "show", f"{identity}:rust-frontend/tests/{name}")
        require(sha256(content).hexdigest() == checksum, "Changed 010 input")
        raw[name] = content
    raw[focus.RAIL] = focus.instrument(raw[focus.RAIL].decode()).encode()
    return identity, {k: sha256(v).hexdigest() for k, v in raw.items()}


def records(root):
    original, probes = historical()
    matrix = checked(ROOT / "docs/acceptance/018/matrix.json")
    proof = matrix["groups"]["A"]
    meta = dict(
        batch=matrix["batch"],
        group="A",
        run=proof["run"],
        web=proof["frontendSha256"],
        pins=read_pins(ROOT / "integration/batches/018.json"),
        original=original,
        probe=focus.HISTORICAL,
        driver=digest(Path(focus.__file__)),
    )
    first = root / "historical"
    require(
        b"Failed to create NETLINK_ROUTE socket: Operation not permitted"
        in (first / "prepare.log").read_bytes()
        and not (first / "results.jsonl").read_bytes()
        and not (first / "inputs.json").exists(),
        "Check initial sandbox failure",
    )
    yield dict(
        setup=dict(state="not-run", phase="prepare", log=digest(first / "prepare.log")),
        driverSave=digest(Path(save.__file__)),
        **meta,
    )
    with TemporaryDirectory() as tmp:
        cases = save.scenarios(Path(tmp))
        probes.update({file: digest(Path(tmp) / file) for _, _, file in cases})
    rail = [("rail", e, focus.RAIL) for e in focus.ENGINES] + [("accessible", "chromium", focus.ZOOM)]
    seen = set()
    for name, jobs, reader in (("isolated", rail, focus.parse), ("save", cases, save.analyze)):
        folder = root / name
        index = checked(folder / "inputs.json")
        attempt = index["attempt"]
        require(
            re.fullmatch("[a-f0-9]{32}", attempt)
            and attempt not in seen
            and index == dict(meta, attempt=attempt, jobs=list(map(list, jobs))),
            "Mixed focus inputs",
        )
        seen.add(attempt)
        rows = map(json.loads, (folder / "results.jsonl").read_bytes().splitlines())
        for row, (job, engine, file) in zip(rows, jobs, strict=True):
            log = folder / f"{job}-{engine}.log"
            code = row["exit"]
            require(type(code) is int and code in (0, 1), "Unexpected process exit")
            expected = dict(
                job=job,
                engine=engine,
                script=probes[file],
                exit=code,
                log=digest(log),
                state="failed" if code else "passed",
                detail=reader(job, engine, log.read_text(), code),
            )
            require(row == expected, "Changed focus receipt")
            yield dict(attempt=attempt, **expected)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    rows = list(records(args.root.resolve(strict=True)))
    with args.output.open("x") as out:
        for row in rows:
            print(json.dumps(row, allow_nan=False, separators=(",", ":")), file=out)
    raise SystemExit(int(any(row["state"] != "passed" for row in rows[1:])))
