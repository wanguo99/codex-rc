"""010 F24-050. Verify the published ordinary boot refusals, or collect into new private storage."""

import argparse
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path

from batch import require
from candidate_controls import bound
import candidate_migration as candidate
import candidate_migration_data as direct
from migration_review import encoded, proof, same
import migration_review_lab as isolation
from scripts.build.common import digest
from verify_matrix import checked

PROBE = "migration_startup_probe.py"
REF = "01b20882fb4d6966bfa6f2911589c16c15a947768607e06b195abffaaadbe0bd"
CASES = ("pipe24", "tty24", "pipe25", "tty25")
OUTPUT = direct.PUBLIC / "migration/startup.json"
TOOLS = {
    "candidate_controls.py": "84a7cde18b419ff84625ae752c958f9873a1b0273e2b85f95b694b0286b3a4e1",
    "candidate_migration.py": "cd50fe91672948ea88849e08177a396e9760724f7e96f75292fbb929b44accc7",
    "candidate_migration_data.py": "41e9e465c695c4e696cb5faa49aaf0e418ae4c48e00c8572ef5a309ad6119b1c",
    PROBE: REF,
}


def expected(name):
    require(name in CASES, "Unknown ordinary startup condition")
    tty = name.startswith("tty")
    return encoded(
        dict(
            case=name,
            sourceSchema=int(name[-2:]),
            tty=tty,
            refusalExit=1,
            reason="unmarked-directory" if tty else "requires-terminal",
            stdoutBytes=0,
            frozenUnchanged=True,
            copyUnchanged=True,
            markerCreated=False,
        )
    )


def sources():
    stamp, matrix = direct.sources()
    for name, value in TOOLS.items():
        script = candidate.TOOLS / name
        require(script.resolve() == script and digest(script) == value, "Different ordinary startup fixture")
    return dict(
        source=stamp,
        programs=proof(matrix, "CD"),
        fixtures=candidate.offline_checks.FIXTURE_SHA,
        tools=TOOLS | {Path(__file__).name: digest(Path(__file__))},
    )


def validate(meta, data, root=None):
    """Use only original observations. Match each private exit, case and exact sanitized output when present."""
    actual = data.copy()
    rows = actual.pop("results")
    same(actual, meta)
    if root:
        log = root / "attempts.jsonl"
        require(
            log.resolve() == log and log.read_bytes() == b"".join(encoded(row) for row in rows),
            "Changed startup attempts",
        )
    for row, (group, name) in zip(rows, product("CD", CASES), strict=True):
        raw = expected(name)
        same(row, dict(json.loads(raw), group=group, exit=0, passed=True, log=sha256(raw).hexdigest()))
        if root:
            file = root / f"{group}-{name}.private"
            require(file.resolve() == file and file.read_bytes() == raw, "Different private outcome")


def trial(*args):
    return bound(isolation.trial, PROBE=PROBE, CASES=CASES, encoded=expected)(*args)


def run(meta, matrix, output):
    stamp = meta["source"]
    candidate.verify(matrix, stamp)
    require(
        output.parent.stat().st_uid == os.geteuid() and not output.parent.stat().st_mode & 0o077,
        "Use private storage",
    )
    setup = candidate.adapter(stamp, "offline")
    lab, programs, report = setup.prepare(matrix, output, "010", isolation.HELPER)
    same(report["programs"], meta["programs"])
    with (lab / PROBE).open("xb") as f:
        f.write((candidate.TOOLS / PROBE).read_bytes())
    rows = []
    with (output / "attempts.jsonl").open("xb") as stream:
        for group, name in product("CD", CASES):
            setup.check_fixtures(lab)
            binary = programs[group]
            checksum = meta["programs"][group]["binarySha256"]
            require(digest(binary) == checksum and digest(lab / PROBE) == REF, "Changed launch inputs")
            row = trial(output, lab, binary, group, name)
            stream.write(encoded(row))
            stream.flush()
            rows.append(row)
            print(group, name, row["exit"], "expected refusal" if row["passed"] else "review", flush=True)
            require(digest(binary) == checksum and digest(lab / PROBE) == REF, "Changed inputs after boot")
    data = dict(meta, results=rows)
    with (output / "startup.json").open("xb") as f:
        f.write(encoded(data, 2))
    validate(meta, data, output)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--run", type=Path, metavar="MATRIX")
    cli.add_argument("--root", type=Path, help="Private folder. Must not exist for --run")
    cli.add_argument("--publish", action="store_true")
    args = cli.parse_args()
    meta = sources()
    root = args.root.absolute() if args.root else None
    require(not (args.run or args.publish) or root, "Private storage required")
    if args.run:
        require(not args.publish, "Review private attempts first")
        run(meta, args.run.absolute(), root)
        return
    data = checked(root / "startup.json" if root else OUTPUT)
    validate(meta, data, root)
    if args.publish:
        direct.publish(OUTPUT, data)
    same(data, checked(OUTPUT))
    print("010 ordinary startup: 8 expected refusals. No implicit migration observed.")


if __name__ == "__main__":
    os.umask(0o077)
    main()
