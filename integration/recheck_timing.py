"""Re-use the 017 service adapter with exactly the reviewed 009/010 diagnostic scripts."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import os

from batch import BE, ROOT, git, read_pins, require
import candidate_timing as timing
import timing_review as gestures
from evidence import context, checked_group
from scripts.build.common import digest

CASES = {"chat_controls": ("hit", "stable"), "late": ("timing",), "order_keys": ("edge",)}


def program(pins, case, mode):
    require(mode in CASES[case], "Wrong measurement")
    if case == "order_keys":
        edge, expected = timing.ADDITIONAL[case]
        name = edge.FILE
        raw = git(ROOT, "show", pins[BE] + ":" + name)
        code = edge.script(raw)
    else:
        name = "scripts/" + gestures.SCRIPTS[case][0]
        raw = git(ROOT, "show", pins[BE] + ":" + name)
        code = gestures.observe(case, raw, *gestures.MODES[mode]).encode()
        reviewed = {
            x["probe"]
            for x in json.loads(timing.SOURCE.read_bytes())
            if (x["case"], x["mode"]) == (case, mode)
        }
        require(len(reviewed) == 1, "Unknown observation")
        expected = reviewed.pop()
    require(sha256(code).hexdigest() == expected, "Changed observer")
    return name, raw, code


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    path = ROOT / "integration/batches/017.json"
    pins = read_pins(path)
    matrix = args.matrix.resolve(strict=True)
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, "D")
    receipt = json.loads((ROOT / "docs/acceptance/017/matrix.json").read_bytes())
    require(proof == receipt["groups"]["D"] and source[0]["batch"] == receipt["batch"], "Expected 017 D")
    programs = {(k, v): program(pins, k, v) for k in CASES for v in CASES[k]}
    output = args.output.absolute()
    output.mkdir(mode=0o700)
    failed = False
    with (output / "observed.jsonl").open("x") as stream:
        for (case, mode), measured in programs.items():
            folder = output / (case + "-" + mode)
            code = timing.execute(
                matrix, path, "D", target, folder, case, measured, Path.home() / ".cache/ms-playwright"
            )
            log = folder / "captures" / (case + ".log")
            require(digest(target / "backend/codex-rc") == proof["binarySha256"], "Wrong binary")
            data = timing.counts(case, mode, log.read_text(), code)
            row = dict(
                batch=receipt["batch"],
                run=proof["run"],
                case=case,
                mode=mode,
                exit=code,
                log=digest(log),
                original=sha256(measured[1]).hexdigest(),
                probe=sha256(measured[2]).hexdigest(),
                facts=data,
            )
            print(json.dumps(row, separators=(",", ":")), file=stream, flush=True)
            print(case, mode, code, flush=True)
            failed |= code != 0
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
