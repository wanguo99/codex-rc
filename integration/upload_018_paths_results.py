"""Recompute directory outcomes directly from per-attempt private output."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import require
from evidence import context
import replay
from rollup import identity
from scripts.build.common import digest
from upload_018 import fixed
import upload_018_paths as paths
from upload_018_results import certified


def export(matrix, folders):
    source = context(matrix, fixed())
    require(source[0]["batch"] == paths.BATCH, "Expected 018 assembly")
    probes = {name: sha256(data).hexdigest() for name, data in paths.fixtures().items()}
    expected = {}
    seen = set()
    for folder in folders:
        run = json.loads((folder / "run.json").read_bytes())
        attempt = run["attempt"]
        require(
            run["phase"] == "complete"
            and run["batch"] == paths.BATCH
            and run["runner"] == digest(Path(paths.__file__))
            and run["fixtures"] == probes
            and attempt not in seen
            and re.fullmatch("[0-9a-f]{32}", attempt),
            "Wrong directory driver, duplicate or incomplete attempt",
        )
        seen.add(attempt)
        (group,) = run["groups"]
        if group not in expected:
            expected[group] = certified(matrix, source, group)
        proof, served = expected[group]
        require(proof == run["groups"][group], "Different build")
        raw = "base-results.jsonl" if run["state"] == "failed" else "results.jsonl"
        require(
            list(folder.glob("*results.jsonl")) == [folder / raw] and not (folder / raw).is_symlink(),
            "Ambiguous evidence",
        )
        rows = [json.loads(line) for line in (folder / raw).read_bytes().splitlines()]
        journal = [json.loads(line) for line in (folder / "attempts.jsonl").read_bytes().splitlines()]
        scope = list(map(tuple, run["inputs"]))
        require(scope and len(set(scope)) == len(scope), "Empty or repeated input")
        failed = False
        for key, row, begin, end in zip(scope, rows, journal[::2], journal[1::2], strict=True):
            current, case, engine, view = key
            require(
                current == group
                and case in paths.CASES_018
                and engine in paths.paired.ENGINES
                and view in ("desktop", "touch")
                and (not case.startswith("mobile") or view == "touch")
                and key == identity(row) == identity(begin) == identity(end)
                and begin["attempt"] == end["attempt"] == attempt
                and begin["phase"] == end["phase"] == "probe"
                and begin["state"] == "started"
                and type(end["elapsedMs"]) is int
                and end["elapsedMs"] >= 0
                and type(end["exit"]) is int,
                "Unrecognized input or incorrect journal",
            )
            log = folder / ("-".join(key) + ".log")
            require(not log.is_symlink() and digest(log) == end["logSha256"], "Changed private proof")
            data = log.read_bytes()
            result = paths.readout(key, end["exit"], data.splitlines(), served, proof)
            state = (
                "passed" if result["passed"] else "extra-check-failed" if result["basePassed"] else "failed"
            )
            result.update(
                attempt=attempt,
                state=state,
                elapsedMs=end["elapsedMs"],
                logSha256=end["logSha256"],
                **replay.diagnostics(data),
            )
            require(result == row and state == end["state"], "Altered verdict")
            failed |= not result["passed"]
            yield result
        require(run["state"] == ("failed" if failed else "finished"), "Wrong overall verdict")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("folders", type=Path, nargs="+")
    args = parser.parse_args()
    rows = list(export(args.matrix.resolve(strict=True), args.folders))
    with args.output.open("x") as stream:
        for row in rows:
            print(json.dumps(row, separators=(",", ":")), file=stream)
