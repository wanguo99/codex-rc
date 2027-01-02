"""Verify HTTPS and settings through A -> B -> A, then restore the pre-B private snapshot separately."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, read_pins, require
from ab024_services import P0, LOCK, PINS, BATCH
import batch_integrity as lab
from candidate_controls import bound
from evidence import checked_group, context
from rollup import tls_files
from scripts.build.common import digest, read

PROBE = "binary_switch_024_probe.py"


def sandbox(src, out, targets):
    command = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", sys.prefix):
        command.extend(["--ro-bind", path, path])
    env = dict(
        PATH="/usr/bin:/bin",
        HOME="/r/home",
        TMPDIR="/r",
        LANG="C.UTF-8",
        CODEX_RC_UPDATE_CHECKS="0",
        PYTHONPATH="/lab/backend:/lab/tests:/lab/scripts:/lab/fe/scripts:/lab/fe/scripts/frontend_acceptance",
        PYTHONDONTWRITEBYTECODE="1",
    )
    with TemporaryDirectory(dir=out) as work:
        (Path(work) / "home").mkdir(mode=0o700)
        command.extend(
            [
                "--tmpfs",
                "/etc/ssh",
                "--tmpfs",
                "/tmp",
                "--dev",
                "/dev",
                "--proc",
                "/proc",
                "--ro-bind",
                src,
                "/lab",
                "--bind",
                work,
                "/r",
            ]
        )
        for group, target in targets.items():
            command.extend(
                [
                    "--ro-bind",
                    target / "backend/codex-rc",
                    "/rc/" + group,
                    "--ro-bind",
                    target / "frontend/dist",
                    "/dist/" + group,
                ]
            )
        command.extend(["--chdir", "/lab", "--", sys.executable, "-B", PROBE])
        with (out / "switch.out").open("xb") as stdout, (out / "switch.err").open("xb") as stderr:
            return subprocess.run(
                command, env=env, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, timeout=220
            ).returncode


def verify(text, assets):
    lines = text.splitlines()
    require(
        len(lines) == 7
        and lines[0] == "Codex RC configuration is valid."
        and re.fullmatch("HTTPS certificate SHA-256: [a-f0-9]{64}", lines[1]),
        "Expected private HTTPS initialization",
    )
    lines = lines[2:]
    require(
        lines[-1] == "PASS: 5 v2 HTTP operations validated against the reference route models",
        "Incomplete service validation",
    )
    for i, (group, before, after, width) in enumerate(
        [("A", 0, 1, 73), ("B", 1, 2, 86), ("A", 2, 2, 86), ("A", 1, 1, 73)]
    ):
        require(
            lines[i].startswith("STEP ")
            and json.loads(lines[i][5:])
            == dict(step=i, group=group, before=before, after=after, width=width, assets=assets[group]),
            "Changed Web, revision or width",
        )


def run(args):
    require(
        __debug__ and os.geteuid() and sys.prefix != sys.base_prefix and digest(PINS) == LOCK,
        "Private Python and 024 pins required",
    )
    matrix = args.matrix.resolve(strict=True)
    out = args.output.resolve()
    pins = read_pins(PINS)
    frozen = context(matrix, pins)
    public = read(ROOT / "docs/acceptance/024/matrix.json")
    require(frozen[0]["batch"] == public["batch"] == BATCH, "Wrong batch")
    targets, assets = {}, {}
    for group in "AB":
        target, proof = checked_group(matrix, frozen, group)
        require(
            proof == public["groups"][group] and digest(target / "backend/codex-rc") == proof["binarySha256"],
            "Different executable",
        )
        targets[group] = target
        assets[group] = tls_files(target / "frontend/dist")
    require(assets["A"] != assets["B"], "Indistinguishable Web builds")
    src = out / "src"
    if not args.read:
        require(
            out.is_relative_to(ROOT / ".local") and not out.is_relative_to(matrix),
            "Private fresh output required",
        )
        out.mkdir(mode=0o700)
        bound(lab.prepare, FIXTURE=P0)(pins, src)
        shutil.copyfile(Path(__file__).with_name(PROBE), src / PROBE)
        code = sandbox(src, out, targets)
        (out / "exit").write_text(str(code) + "\n")
    require(digest(src / PROBE) == digest(Path(__file__).with_name(PROBE)), "Changed probe")
    require(
        (out / "exit").read_text() == "0\n" and not (out / "switch.err").read_bytes(),
        "Review retained failure",
    )
    text = (out / "switch.out").read_text()
    verify(text, assets)
    print("\n".join(text.splitlines()[2:]))


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--read", action="store_true")
    run(cli.parse_args())
