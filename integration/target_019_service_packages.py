"""019. Cross-check H029/H091/H101 on each packaged Python service, not only the source fixture."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sys

from batch import ROOT, require
from candidate_controls import bound
from evidence import checked_group, context
from scripts.build.common import digest
import target_019_service as compare
from timing_review import change

ORIGINAL = "868d4ed84a4f5bcf69209193f39e0b24112a75182c93ad6d5b079bd4acff7528"
WORKSPACE = "9b70ca7482ad9815b9b0d5edff5d021d41371c6893e9a4bf0deba3b29acd56ae"
CASES = ("H029", "H091", "H101")
MODES = ("account", "anonymous", "api_key")
CLIENT = "target_019_service_probe.py"
DIFFERENCE = "Python reference difference: older snapshot still exposes pending counts"


def prepare(src, group, pins):
    require(group in ("A", "B"), "Expected Python group")
    compare.direct.integrity.prepare(pins, src)
    start = Path(__file__).with_name("reconcile_state.py")
    require(digest(start) == ORIGINAL, "Review single-file startup")
    launch = src / start.name
    launch.write_text(change(start.read_text(), '["/rc/A", "-c", config]', f'["/rc/{group}", "-c", config]'))
    scripts = src / "scripts"
    frame = scripts / "test_rust_workspace_frames.py"
    fleet = scripts / "test_rust_fleet_diagnostics.py"
    require(digest(frame) == WORKSPACE and digest(fleet) == compare.FLEET, "Review diagnostics fixture")
    pending = src / compare.held.SCRIPT
    pending.write_text(compare.held.driver(pending.read_bytes()))
    project = scripts / "test_rust_project_boundary.py"
    project.write_text(compare.project_probe(project.read_bytes()))
    client = Path(__file__).with_name(CLIENT)
    for case in CASES:
        shutil.copyfile(client, src / (case + ".py"))
    return {f.name: digest(f) for f in (client, launch, frame, fleet, pending, project)}


def observe(case, raw):
    text = raw.decode()
    require(case in CASES, "Unknown direct case")
    validated = re.findall(
        r"^PASS: (\d+) v2 HTTP operations validated against the reference route models$", text, re.M
    )
    require(len(validated) == 1 and int(validated[0]) > 0, "Missing route checks")
    runs = re.findall(r"^INT packaged$", text, re.M)
    require(len(runs) == (3 if case == "H029" else 1), "Incomplete single-file runs")
    row = dict(checked=int(validated[0]), processes=len(runs))
    if case == "H029":
        # The original Python-side oracle requires late counts (1, 1, 2) and a non-null age.
        # Do not translate fixture success into agreement with Rust.
        markers = [line for line in text.splitlines() if line == DIFFERENCE or line.startswith("INT H029 ")]
        require(
            markers == [x for mode in MODES for x in (DIFFERENCE, "INT H029 " + mode)],
            "Different overlap result",
        )
        row.update(modes=list(MODES), recent=[None] * 3, delayed=[1, 1, 2], delayedAgeVisible=True)
    elif case == "H091":
        held = re.findall(r"^INT held (\d{3}) (\d{3}) (\d+)$", text, re.M)
        require(len(held) == 1, "Missing old-key refusal")
        read, reply, sent = map(int, held[0])
        require(400 <= read <= 599 and sent == 0, "Unverified read or dispatch")
        row.update(H091=read, H092=reply, nativeReplies=sent)
    else:
        project = re.findall(r"^INT H101 (\d) (\d) (\d{3}) (\d) (\d)$", text, re.M)
        require(len(project) == 1, "Missing first-block evidence")
        side, short, code, offset, clean = map(int, project[0])
        require(side == short == 0 and offset == clean == 1, "Wrong upload or additional writes")
        row.update(H101=code, onlyOffsetZero=True, unchangedFiles=True)
    return row


def execute(args):
    require(
        os.geteuid() and __debug__ and sys.prefix != sys.base_prefix and sys.platform == "linux",
        "Private Linux venv required",
    )
    os.umask(0o077)
    pins, _ = compare.reviewed(compare.IDENTITY)
    matrix, root = args.matrix.absolute(), args.output.absolute()
    require(
        root == root.resolve() and root.is_relative_to(ROOT / ".local") and not root.is_relative_to(matrix),
        "Fresh private output required",
    )
    require(
        args.groups and len(set(args.groups)) == len(args.groups) and set(args.groups) <= set("AB"),
        "Review selected groups",
    )
    require(
        args.cases and len(set(args.cases)) == len(args.cases) and set(args.cases) <= set(CASES),
        "Review cases",
    )
    source = context(matrix, pins)
    root.mkdir(mode=0o700)
    batch = source[0]["batch"]
    report = dict(
        batch=batch,
        pins=pins,
        mode="packaged",
        groups=args.groups,
        cases=args.cases,
        contract=compare.CURRENT,
        tools={
            p.name: digest(p)
            for p in (Path(__file__), Path(compare.__file__), Path(__file__).with_name(CLIENT))
        },
    )
    failed = False
    with (root / "packages.jsonl").open("x") as stream:
        for group in args.groups:
            target, proof = checked_group(matrix, source, group)
            program = target / "backend/codex-rc"
            src = root / group
            fixtures = prepare(src, group, pins)
            for case in args.cases:
                folder = root / (group + "-" + case)
                folder.mkdir()
                run = bound(
                    compare.direct.integrity.sandbox, PROBE=case + ".py", parse=lambda g, c, raw: (c, raw)
                )
                status, raw = run(src, folder, group, program)
                require(digest(program) == proof["binarySha256"], "Program changed")
                item = dict(
                    batch=batch,
                    group=group,
                    case=case,
                    run=proof["run"],
                    binary=proof["binarySha256"],
                    web=proof["frontendSha256"],
                    fixtures=fixtures,
                    exit=status,
                    log=sha256(raw).hexdigest(),
                    errors=digest(folder / (group + ".err")),
                )
                observed = {}
                if not status:
                    try:
                        observed = observe(case, raw)
                    except ValueError:
                        item["invalid"] = True
                item.update(observation=observed)
                print(json.dumps(item, separators=(",", ":")), file=stream, flush=True)
                print(group, case, status, observed, flush=True)
                failed |= not observed
    report.update(exit=int(failed), evidence={"packages.jsonl": digest(root / "packages.jsonl")})
    with (root / "019.json").open("x") as stream:
        print(json.dumps(report, separators=(",", ":")), file=stream)
    return int(failed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--groups", nargs="+", choices=list("AB"), default=list("AB"))
    cli.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    raise SystemExit(execute(cli.parse_args()))
