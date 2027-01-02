"""INT-060. Independent B and D H064 checks on packaged 023 programs in private networks."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from uuid import uuid4

from batch import ROOT, read_pins, require
import batch_integrity as lab
from candidate_controls import bound
from evidence import checked_group, context
from scripts.build.common import digest
from waits_023 import BATCH, LOCK

PINS = ROOT / "integration/batches/023.json"
PROBE = "quota_service_023_probe.py"
FILES = {
    "scripts/test_rust_usage.py": "1a4d4b9c223a08a71759831935dc5a1c2393d3166421f7e037b9c0a6c5a1f361",
    "scripts/test_rust_admission.py": "78351d4939b356a46d9ee920fd0ea846271b942ea1482244f6e6b08b30088eaf",
    "target_019_service_probe.py": "fe17511b2bb92565d16e786e44bb1b68c078d48ea230c54f13c432d27c201252",
}


def candidate(matrix):
    require(digest(PINS) == LOCK, "Review changed 023 inputs")
    pins = read_pins(PINS)
    public = json.loads((ROOT / "docs/acceptance/023/matrix.json").read_bytes())
    src = context(matrix, pins)
    require(src[0]["batch"] == public["batch"] == BATCH, "Different matrix")
    result = {}
    for group in "BD":
        target, proof = checked_group(matrix, src, group)
        require(proof == public["groups"][group], "Different group")
        result[group] = (target / "backend/codex-rc", proof)
    return pins, result


def startup():
    path = Path(__file__).with_name("reconcile_state.py")
    require(
        digest(path) == "868d4ed84a4f5bcf69209193f39e0b24112a75182c93ad6d5b079bd4acff7528",
        "Review packaged startup",
    )
    return path.read_bytes().replace(b'["/rc/A", "-c", config]', b'["/rc/B", "-c", config]')


def stage(src, pins):
    lab.prepare(pins, src)
    for name in (PROBE, "target_019_service_probe.py"):
        shutil.copyfile(Path(__file__).with_name(name), src / name)
    (src / "reconcile_state.py").write_bytes(startup())
    require(all(digest(src / k) == v for k, v in FILES.items()), "Review changed quota fixtures")


def run(matrix, output):
    os.umask(0o077)
    require(
        os.geteuid()
        and __debug__
        and sys.prefix != sys.base_prefix
        and output.resolve() == output
        and output.is_relative_to(ROOT / ".local")
        and not output.is_relative_to(matrix)
        and output.parent.stat().st_uid == os.geteuid()
        and not output.parent.stat().st_mode & 0o077,
        "Private venv and workspace required",
    )
    pins, groups = candidate(matrix)
    output.mkdir(mode=0o700)
    src = output / "src"
    stage(src, pins)
    run = bound(lab.sandbox, PROBE=PROBE, parse=lambda g, c, raw: c)
    report = dict(
        attempt=uuid4().hex,
        pins=pins,
        batch=BATCH,
        tool=digest(Path(__file__)),
        probe=digest(src / PROBE),
        rows={},
    )

    def save():
        tmp = output / "result.tmp"
        tmp.write_text(json.dumps(report) + "\n")
        tmp.replace(output / "result.json")

    for group, (_, proof) in groups.items():
        report["rows"][group] = dict(state="not-run", run=proof["run"], binary=proof["binarySha256"])
    save()
    for group, (program, proof) in groups.items():
        row = report["rows"][group]
        row["state"] = "running"
        save()
        code = run(src, output, group, program)
        require(digest(program) == proof["binarySha256"], "Program changed")
        row.update(
            state="failed" if code else "finished",
            exit=code,
            output=digest(output / (group + ".out")),
            errors=digest(output / (group + ".err")),
        )
        save()
        print(group, code, flush=True)
    return int(any(row["exit"] for row in report["rows"].values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raise SystemExit(run(args.matrix.resolve(strict=True), args.output.absolute()))
