"""010 H101 destination. One disposable, disconnected namespace per user action."""

import argparse
from itertools import product
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, read_pins
from completion_groups import STAGE
from evidence import checked_group, context
import paired
from rollup import tls_files
from scripts.build.common import digest, read, require
from upload_destination_probe import CASES
from web_lab import run_browser

HERE = Path(__file__).resolve().parent
PUBLIC = ROOT / "docs/acceptance/010"
PINS = HERE / "batches/010.json"
FREEZE = {
    "batch": "98c1af6c168e4b39a98d1f5aa26a67f4",
    "snapshot": "6f6f1254b98b5375852009809f77f6392ff5651670a4b7c3d189106760f01bf7",
    "versions": "72b8d871a5014eb0f224cf1868a3e009bc3688f88163606588b36ec9d53954e4",
}
MATRIX = "40a0e693580caab9910849825763773f13ed8796a64a36ba8ce72dc17e76d535"
FIXTURES = ("upload_destination_probe.py", "upload_destination_pair.mjs")
PROFILES = tuple("-".join(p) for p in product("ABCD", paired.ENGINES, ("desktop", "touch"), CASES))
FIRST = tuple(p for p in PROFILES if "chromium-desktop" in p)


def tools():
    files = (*FIXTURES, "upload_destination.py", "completion_groups.py", "web_lab.py", "paired.py")
    require(all((HERE / f).resolve() == HERE / f for f in files), "Changed source path")
    return {name: digest(HERE / name) for name in files}


def public():
    path = PUBLIC / "matrix.json"
    require(
        digest(PINS) == "836184f1587c313961fac72125bc6ff3f9fa51725fb4ba480bec4705a1803c62"
        and read(PUBLIC / "freeze.json") == FREEZE
        and digest(PUBLIC / "versions.json") == FREEZE["versions"]
        and digest(path) == MATRIX,
        "Need the approved 010 assembly",
    )
    pins = read_pins(PINS)
    data = read(path)
    require(
        FREEZE == {k: data[k] for k in FREEZE}
        and pins == {k: row["commit"] for k, row in data["branches"].items()}
        and set(data["groups"]) == set("ABCD"),
        "Wrong 010 branches or groups",
    )
    return pins, data


def bind(matrix):
    pins, data = public()
    src = context(matrix, pins)
    require(
        src[0]["branches"] == data["branches"] and src[1] == data["sources"] and src[2] == FREEZE,
        "Wrong private assembly",
    )
    groups, targets = {}, {}
    for group in "ABCD":
        target, proof = checked_group(matrix, src, group)
        require(proof == data["groups"][group], "Profile does not match the published run")
        targets[group] = target
        served = tls_files(target / "frontend/dist")
        require(
            served["publicFiles"] + sum(served["compressedFiles"].values()) == proof["frontendFiles"],
            "Incomplete web distribution",
        )
        groups[group] = dict(
            run=proof["run"],
            web=proof["frontendSha256"],
            served=served,
            service=pins["main"] if group in "AB" else proof["binarySha256"],
        )
    return targets, dict(number="010", freeze=FREEZE, matrix=MATRIX, pins=pins, groups=groups, tools=tools())


def stage(temp, target, matrix, browsers, group):
    # Reuse the audited 007 offline npm preparation helper; no 007 Web, service or fixtures.
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", ROOT, matrix, browsers, Path(sys.prefix)):
        cmd.extend(["--ro-bind", path, path])
    cmd += ["--tmpfs", "/etc/ssh", "--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev"]
    cmd += ["--bind", temp, temp, "--chdir", ROOT, "--", sys.executable, "-EsB", "-c", STAGE]
    with (temp.parent / f"{group}-prepare.log").open("xb") as log:
        subprocess.run(
            [*cmd, temp, target, matrix, browsers, group],
            check=True,
            env=dict(PATH="/usr/bin:/bin", HOME="/tmp", TMPDIR="/tmp", LANG="C.UTF-8"),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    source = temp / "src"
    for name in FIXTURES:
        dest = source / "scripts/frontend_acceptance" / name
        require(not dest.exists() and dest.resolve() == dest, "Unexpected fixture")
        shutil.copyfile(HERE / name, dest)
    binary = source / "candidate"
    require(not binary.exists() and binary.resolve() == binary, "Unexpected candidate")
    if group in "CD":
        shutil.copyfile(target / "backend/codex-rc", binary)
        binary.chmod(0o700)
    return source


def invocation(source, common, label):
    require(label in PROFILES, "Unknown profile")
    group, engine, view, case = label.split("-")
    inputs = common["groups"][group]
    scripts = Path("scripts/frontend_acceptance")
    require(
        paired.manifest(source / "frontend/dist")["sha256"] == inputs["web"]
        and all(digest(source / scripts / f) == common["tools"][f] for f in FIXTURES)
        and digest(source / scripts / "registry_fixture.mjs")
        == "9ba8318d6dbbf039d83254fc238b4794260fa78e3476c468fdc7b5ec92f8bb0a"
        and (group in "AB" or digest(source / "candidate") == inputs["service"]),
        "Changed service or fixture",
    )
    cmd = [sys.executable, "-B", "-W", "error", str(scripts / FIXTURES[0]), group, case]
    return engine, cmd + (["--narrow"] if view == "touch" else [])


def run(args):
    os.umask(0o077)
    require(os.geteuid() and sys.prefix != sys.base_prefix and __debug__, "Use an unprivileged venv")
    matrix, browsers = args.matrix.resolve(strict=True), args.browsers.resolve(strict=True)
    folder = args.folder.absolute()
    require(
        folder == folder.resolve()
        and not any(folder.is_relative_to(p) for p in (ROOT, matrix, browsers, Path(sys.prefix)))
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Use a new directory beneath private storage",
    )
    require(len(set(args.profiles)) == len(args.profiles), "Duplicate profile")
    targets, common = bind(matrix)
    folder.mkdir(mode=0o700)
    with (folder / "source.json").open("x") as file:
        print(json.dumps(common, sort_keys=True), file=file)
    failed = False
    with (folder / "outcomes.jsonl").open("x") as out:
        for group, target in targets.items():
            labels = [p for p in PROFILES if p in args.profiles and p.startswith(group + "-")]
            if not labels:
                continue
            with TemporaryDirectory(dir=folder) as temp:
                source = stage(Path(temp), target, matrix, browsers, group)
                for label in labels:
                    engine, cmd = invocation(source, common, label)
                    status = run_browser(source, browsers, folder, engine, label, cmd)
                    log = folder / (label + ".log")
                    row = dict(label=label, exit=status.returncode, log=digest(log))
                    print(json.dumps(row, sort_keys=True), file=out, flush=True)
                    print(label, "observation exit", status.returncode, flush=True)
                    failed |= status.returncode != 0
    require(common["tools"] == tools(), "Changed drivers during experiment")
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    parser.add_argument("--profiles", nargs="+", choices=PROFILES, default=FIRST)
    raise SystemExit(run(parser.parse_args()))
