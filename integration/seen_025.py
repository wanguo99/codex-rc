"""025 C/D. Replay both original BASE-12 Chromium seen suites on each Rust single file."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import sys

from ab024_seen import MODES, stage
from batch import BE, FE, ROOT, git, require
from h108_025 import inputs
from scripts.build.artifacts import manifest
from scripts.build.common import digest, read
from web_lab import run_browser

SCRIPTS = {
    "rust_order_seen.mjs": "ba0f896a087934f3e7a1358b17bd40922e8464ee6839679a5ec3561875ab53f8",
    "test_rust_order_seen.py": "337cbb26324591f593fb0c1d6ec17fdbae46c3d940fd9bd677873f725a35ef1c",
    "test_rust_workspace_frames.py": "9b70ca7482ad9815b9b0d5edff5d021d41371c6893e9a4bf0deba3b29acd56ae",
}


def verify(mode, code, text):
    expected = [line for case in MODES[mode] for line in ["Rust " + case, "PASS Rust " + case]]
    expected.append("PASS: 10 v2 HTTP operations validated against the reference route models")
    return type(code) is int and code == 0 and text.splitlines() == expected


def run(args):
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Use a private virtual environment")
    if not args.read:
        require(
            args.deps
            and args.output.is_relative_to(ROOT / ".local")
            and not args.output.is_relative_to(args.matrix),
            "Use fresh scratch and prepared dependencies",
        )
        args.output.mkdir(mode=0o700)
    expected = {}
    for i, group in enumerate("CD"):
        pins, target, proof = inputs(args.matrix, group)
        tree = pins["main"] + ":frontend" if group == "C" else pins[FE] + ":rust-frontend"
        src = args.output / group / "src"
        if not args.read:
            stage(src, target, args.deps[i], tree, pins["main"], pins[BE])
            shutil.copyfile(target / "backend/codex-rc", src / "candidate")
            (src / "candidate").chmod(0o500)
        require(
            manifest(src / "frontend/dist")["sha256"] == proof["frontendSha256"]
            and digest(src / "candidate") == proof["binarySha256"],
            "Wrong candidate",
        )
        for name, sha in SCRIPTS.items():
            script = src / "scripts" / name
            require(
                digest(script) == sha
                and script.read_bytes() == git(ROOT, "show", pins[BE] + ":scripts/" + name),
                "Changed BASE-12 fixture",
            )
        expected[group] = dict(backend=pins[BE], binary=proof["binarySha256"], web=proof["frontendSha256"])

    def exercise(job):
        group, mode = job
        out = args.output / group
        cmd = [
            sys.executable,
            "-B",
            "scripts/test_rust_order_seen.py",
            "candidate",
            "--candidate-only",
            "--dist",
            "frontend/dist",
        ]
        if mode == "replay":
            cmd.append("--replay-orders")
        result = out / (mode + ".json")
        log = out / (mode + ".log")
        if not args.read:
            code = run_browser(
                out / "src", Path.home() / ".cache/ms-playwright", out, "chromium", mode, cmd
            ).returncode
            with result.open("x") as stream:
                json.dump(
                    dict(
                        **expected[group], group=group, mode=mode, exit=code, command=cmd[1:], log=digest(log)
                    ),
                    stream,
                )
        row = read(result)
        require(
            row
            == dict(
                **expected[group], group=group, mode=mode, exit=row["exit"], command=cmd[1:], log=digest(log)
            ),
            "Wrong receipt",
        )
        ok = verify(mode, row["exit"], log.read_text())
        print(group, mode, row["exit"], "pass" if ok else "review", flush=True)
        return ok

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(exercise, [(group, mode) for group in "CD" for mode in MODES]))
    return int(not all(outcomes))


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--read", action="store_true")
    cli.add_argument("--deps", type=Path, nargs=2, metavar=("C", "D"))
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    args.output = args.output.resolve()
    raise SystemExit(run(args))
