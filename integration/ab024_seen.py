"""024 A/B replay of the pinned two-visit Python/Chromium fixture with untouched Web assets."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import sys

from batch import BE, FE, ROOT, git, read_pins, require
from evidence import checked_group, context
from prepare_matrix import extract
from scripts.build.artifacts import manifest
from scripts.build.common import digest, read
from web_lab import run_browser

PINS = ROOT / "integration/batches/024.json"
ROUTING = "3f99ad9d984f327e2f862076c293c250560657fe"
KIND = ("saved", "newer", "removed", "failed")
MODES = {"natural": KIND, "replay": tuple(f"{k}-{f}" for k in KIND for f in ("history", "control"))}


def stage(src, target, modules, tree, main, fixture):
    extract(ROOT, main, src, ("backend", "tests"))
    extract(ROOT, fixture, src, ("scripts",))
    extract(ROOT, tree, src / "frontend")
    shutil.copytree(target / "frontend/dist", src / "frontend/dist")
    require(
        digest(modules / "package-lock.json") == digest(src / "frontend/package-lock.json"), "Lock mismatch"
    )
    shutil.copytree(
        modules / "node_modules",
        src / "frontend/node_modules",
        symlinks=True,
        ignore=shutil.ignore_patterns(".vite", ".vite-temp"),
    )


def run(args):
    require(__debug__ and os.geteuid() and sys.prefix != sys.base_prefix, "Use private non-root Python")
    require(
        digest(PINS) == "d63eec4600697ddbd452815a096af46e4384bf15d022c1137f3ec7d4d71cc977",
        "Unexpected 024 pins",
    )
    pins = read_pins(PINS)
    frozen = context(args.matrix, pins)
    public = read(ROOT / "docs/acceptance/024/matrix.json")
    require(public["batch"] == frozen[0]["batch"] == "607cbdfa3bd34190974181cecfcc5796", "Unexpected matrix")
    fixture = ROUTING if args.routing else pins[BE]
    if not args.read:
        require(
            args.deps
            and args.output.is_relative_to(ROOT / ".local")
            and not args.output.is_relative_to(args.matrix),
            "Use private scratch with prepared dependencies",
        )
        args.output.mkdir(mode=0o700)
    for i, group in enumerate("AB"):
        target, proof = checked_group(args.matrix, frozen, group)
        require(proof == public["groups"][group], "Different candidate")
        src = args.output / group / "src"
        tree = (
            git(
                ROOT, "rev-parse", pins["main"] + ":frontend" if group == "A" else pins[FE] + ":rust-frontend"
            )
            .decode()
            .strip()
        )
        if not args.read:
            stage(src, target, args.deps[i], tree, pins["main"], fixture)
        require(manifest(src / "frontend/dist")["sha256"] == proof["frontendSha256"], "Changed dist")
        for path in ["scripts/rust_order_seen.mjs", "scripts/test_rust_order_seen.py"]:
            require((src / path).read_bytes() == git(ROOT, "show", fixture + ":" + path), "Changed script")
        require(
            (src / "frontend/tests/fixture-browser.mjs").read_bytes()
            == git(ROOT, "show", tree + ":tests/fixture-browser.mjs"),
            "Changed browser helper",
        )

    def replay(job):
        group, mode = job
        out = args.output / group
        cmd = [
            sys.executable,
            "-B",
            "scripts/test_rust_order_seen.py",
            "--python-only",
            "--dist",
            "frontend/dist",
        ]
        if mode == "replay":
            cmd.append("--replay-orders")
            if args.control:
                cmd.extend(["--case", "saved-control"])
        result = out / (mode + ".json")
        log = out / (mode + ".log")
        if not args.read:
            code = run_browser(
                out / "src", Path.home() / ".cache/ms-playwright", out, "chromium", mode, cmd
            ).returncode
            result.write_text(
                json.dumps(dict(code=code, command=cmd, fixture=fixture, sha256=digest(log))) + "\n"
            )
        row = read(result)
        require(
            row["fixture"] == fixture and row["sha256"] == digest(log) and row["command"][1:] == cmd[1:],
            "Changed observation",
        )
        text = log.read_text()
        passed = re.findall("^PASS Python (.+)$", text, re.M)
        ok = (
            row["code"] == 0
            and passed == (["saved-control"] if args.control else list(MODES[mode]))
            and re.search(
                "^PASS: [1-9][0-9]* v2 HTTP operations validated against the reference route models$",
                text,
                re.M,
            )
        )
        print(group, mode, "pass" if ok else "review", row["code"], passed, flush=True)
        return bool(ok)

    modes = ("replay",) if args.routing or args.control else tuple(MODES)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(replay, [(group, mode) for group in "AB" for mode in modes]))
    return int(not all(results))


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--deps", type=Path, nargs=2, metavar=("A", "B"))
    supplement = cli.add_mutually_exclusive_group()
    supplement.add_argument(
        "--routing", action="store_true", help="Separate 3f99ad9d route-coordination control"
    )
    supplement.add_argument("--control", action="store_true", help="Separate 02af3be0 control-first case")
    cli.add_argument("--read", action="store_true")
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    args.output = args.output.resolve()
    raise SystemExit(run(args))
