"""007 only. Serial two-device terminal completion on B, C and D, one private namespace per profile."""

import argparse
from itertools import product
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import ROOT
import completion
from evidence import checked_group, context
from offline_checks import reviewed
import paired
from rollup import tls_files
from scripts.build.common import digest, read, require
from web_lab import run_browser

HERE = Path(__file__).resolve().parent
REFERENCE = ROOT / "docs/acceptance/007/completion.json"
A_SHA = "1d76f9854c171ef9d55ed3339a8b15317cb2f9c587360b63da51e64ce3e1914c"
RUST = {
    "completion_groups_probe.py": "ace8dc29326225f820730055c401a504706646720ad41e00df876393827fad46",
    "completion_groups_pair.mjs": "453df85aa8746e6bad3c1803a963f45060be5b77bfef1333961978e4b565e62f",
}
VIEWS = ("desktop", "touch")
PROFILES = tuple("-".join(p) for p in product("BCD", paired.ENGINES, VIEWS))
STAGE = """
import json, socket, sys
from pathlib import Path
assert {dev for _, dev in socket.if_nameindex()} == {"lo"}
sys.path.insert(0, 'integration')
import paired
temp, target, matrix, browsers = map(Path, sys.argv[1:5])
paired.prepare(temp, target, json.loads((matrix/'versions.json').read_bytes()), sys.argv[5], matrix, browsers)
"""


def tools():
    require(REFERENCE.resolve() == REFERENCE and digest(REFERENCE) == A_SHA, "Changed A reference")
    current = completion.tools()
    require(current == read(REFERENCE)["tools"], "Review A and B fixtures")
    require(all(digest(HERE / k) == v for k, v in RUST.items()), "Review Rust fixtures")
    return {**current, **RUST, "completion_groups.py": digest(Path(__file__))}


def bind(matrix):
    pins, published = reviewed("007")
    src = context(matrix, pins)
    require(
        src[0]["branches"] == published["branches"]
        and src[1] == published["sources"]
        and src[2] == {k: published[k] for k in ("batch", "versions", "snapshot")},
        "Wrong 007 assembly",
    )
    targets, groups = {}, {}
    for group in "BCD":
        target, proof = checked_group(matrix, src, group)
        require(proof == published["groups"][group], "Wrong 007 profile")
        targets[group] = target
        served = tls_files(target / "frontend/dist")
        require(
            served["publicFiles"] + sum(served["compressedFiles"].values()) == proof["frontendFiles"],
            "Incomplete assets",
        )
        groups[group] = dict(
            scope="python-source" if group == "B" else "rust-binary",
            run=proof["run"],
            web=proof["frontendSha256"],
            served=served,
        )
        if group != "B":
            binary = target / "backend/codex-rc"
            require(digest(binary) == proof["binarySha256"], "Changed Rust binary")
            groups[group]["binary"] = proof["binarySha256"]
    return targets, dict(number="007", batch=published["batch"], pins=pins, groups=groups, tools=tools())


def stage(temp, target, matrix, browsers, group):
    # Even npm ci --offline runs in its own network namespace. The matrix and repository are read-only.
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
    for name in completion.FIXTURES if group == "B" else RUST:
        path = source / "scripts/frontend_acceptance" / name
        require(not path.exists() and path.resolve() == path, "Unexpected fixture")
        shutil.copyfile(HERE / name, path)
    if group != "B":
        binary = source / "completion-rust"
        require(not binary.exists() and binary.resolve() == binary, "Unexpected binary")
        shutil.copyfile(target / "backend/codex-rc", binary)
        binary.chmod(0o700)
    return source


def invocation(source, common, group, view):
    require(group in common["groups"] and view in VIEWS, "Invalid combination")
    proof = common["groups"][group]
    names = completion.FIXTURES if group == "B" else tuple(RUST)
    scripts = Path("scripts/frontend_acceptance")
    require(
        paired.manifest(source / "frontend/dist")["sha256"] == proof["web"]
        and all(digest(source / scripts / f) == common["tools"][f] for f in names),
        "Changed Web or observer",
    )
    if group != "B":
        require(digest(source / "completion-rust") == proof["binary"], "Changed Rust service")
    cmd = [sys.executable, "-B", "-W", "error", str(scripts / names[0])]
    if view == "touch":
        cmd.append("--narrow")
    return cmd


def run(args):
    os.umask(0o077)
    require(os.geteuid() and sys.prefix != sys.base_prefix and __debug__, "Use unprivileged venv")
    matrix = args.matrix.resolve(strict=True)
    browsers = args.browsers.resolve(strict=True)
    folder = args.folder.absolute()
    require(
        folder == folder.resolve()
        and not any(folder.is_relative_to(p) for p in (ROOT, matrix, browsers, Path(sys.prefix)))
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Use a new directory under a private parent",
    )
    selected = args.profiles
    require(len(set(selected)) == len(selected), "Duplicate input")
    targets, common = bind(matrix)
    folder.mkdir(mode=0o700)
    with (folder / "source.json").open("x") as file:
        print(json.dumps(common, sort_keys=True), file=file)
    failed = False
    with (folder / "outcomes.jsonl").open("x") as out:
        for group, target in targets.items():
            labels = [label for label in PROFILES if label in selected and label.startswith(group + "-")]
            if not labels:
                continue
            with TemporaryDirectory(dir=folder) as temp:
                source = stage(Path(temp), target, matrix, browsers, group)
                for label in labels:
                    _, engine, view = label.split("-")
                    cmd = invocation(source, common, group, view)
                    status = run_browser(source, browsers, folder, engine, label, cmd)
                    log = folder / (label + ".log")
                    row = dict(label=label, exit=status.returncode, log=digest(log))
                    print(json.dumps(row, sort_keys=True), file=out, flush=True)
                    print(label, status.returncode, flush=True)
                    failed |= status.returncode != 0
    require(common["tools"] == tools(), "Tool drift")
    return int(failed)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    p.add_argument("--profiles", choices=PROFILES, nargs="+", default=PROFILES)
    raise SystemExit(run(p.parse_args()))
