"""INT-053. Repeat D with original coordinates, record touch hits, then require a settled target."""

import argparse
import json
from pathlib import Path

from batch import require
from candidate_controls import bound
from candidate_timing import counts
from recheck_timing import program
import service_018 as service
from scripts.build.common import digest
from verify_matrix import checked

NAME = "chat_controls"


def run(args):
    args.pair = "D"
    args.suite = [NAME]
    pins = service.read_pins(service.PINS)
    name, original, probe = program(pins, NAME, "stable" if args.mode == "stable" else "hit")
    if args.mode == "raw":
        probe = original

    def stage(output, matrix, target, proof, pair, pins, env):
        work = service.stage(output, matrix, target, proof, pair, pins, env)
        path = work / name
        require(path.read_bytes() == original, "Wrong source")
        path.write_bytes(probe)
        return work

    execute = bound(service.execute, stage=stage)
    status = bound(service.run, reviewed=bound(service.reviewed, SUITES=args.suite), execute=execute)(args)
    metadata = checked(args.output / "service.json")
    log = args.output / "captures/chat_controls.log"
    data = counts(NAME, "hit" if args.mode == "raw" else args.mode, log.read_text(), status)
    require(metadata["results"]["attempts"][NAME][0]["log"] == digest(log), "Changed observer output")
    record = dict(
        batch=metadata["batch"],
        run=metadata["run"],
        mode=args.mode,
        driver=digest(Path(__file__)),
        probe=digest(args.output / "lab" / name),
        log=digest(log),
        facts=data,
    )
    with (args.output / "gesture.json").open("x") as stream:
        print(json.dumps(record, separators=(",", ":")), file=stream)
    print(args.mode, data)
    return status


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matrix", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("mode", choices=("raw", "hit", "stable"))
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(parser.parse_args()))
