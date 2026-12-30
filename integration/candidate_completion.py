"""Replay the 007 regeneration and two-device probes on the reviewed full 010 matrix."""

import argparse
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from batch import INT, ROOT, git, require
from candidate_methods import BATCH, BOOK, MATRIX, NUMBER, PINS, TOOLS, reviewed
import completion
import completion_groups as groups
from evidence import checked_group, context
import paired
from rollup import tls_files
from scripts.build.common import digest
from verify_matrix import checked

TASKS = {
    "completion": "completion",
    "completion-groups": "completion_groups",
    "regenerate-check": "regenerate_check",
}
PREVIOUS = {
    "completion": "1d76f9854c171ef9d55ed3339a8b15317cb2f9c587360b63da51e64ce3e1914c",
    "completion-groups": "eabed76e239393c6d18872a94c69660eb72088b91e82b95250aa22844a9ce555",
    "regenerate-check": "3a71a85d9a724470b61fdd43dc686fb519e08b44a6fca0f32bf0bb8d46a4e925",
}
WEB = {
    "A": dict(
        publicFiles=105,
        compressedFiles=dict(br=58, gzip=58),
        manifestSha256="d69bf4ab4847112776fe89bbef42e2e9cdf04b597ce737ebdea512d8f0c54ac2",
        compressedSha256="aab0223265b174bab01565b0f6a4a8ec8abec70d67dd9875e4204fe99904f6b1",
    ),
    "B": dict(
        publicFiles=115,
        compressedFiles=dict(br=83, gzip=83),
        manifestSha256="9f097f6a6ad8928b665ab42db2fd28dc97032f34011412c4f4a92c66fdb1b179",
        compressedSha256="fe1e59ecab0e149baf02f7c2f7db848fe081ac32de8d26452938aa1743ff0bfc",
    ),
}
WEB.update(C=WEB["A"], D=WEB["B"])


def scripts():
    """Old reports bind the observer only. No deployment, browser status or verdict is reused."""
    maps = {}
    files = {"completion_results.py", "completion_groups_results.py", "evidence.py", "web_lab.py"}
    for task, expected in PREVIOUS.items():
        path = BOOK.parent / "007" / (task + ".json")
        require(path.resolve() == path and digest(path) == expected, "Reassess historical observer")
        maps[task] = checked(path)["tools"]
        for name, sha in maps[task].items():
            require(digest(TOOLS / name) == sha, "Review observer change: " + name)
            files.add(name)
    require(
        completion.tools() == maps["completion"] and groups.tools() == maps["completion-groups"],
        "Wrong completion scripts",
    )
    for name in sorted(files):
        path = TOOLS / name
        require(
            path.resolve() == path
            and path.read_bytes() == git(ROOT, "show", PINS[INT] + ":integration/" + name),
            "Review frozen integration source: " + name,
        )
    return maps


def common(published):
    evidence = {}
    for group in "BCD":
        row = published["groups"][group]
        served = WEB[group]
        require(
            served["publicFiles"] + sum(served["compressedFiles"].values()) == row["frontendFiles"],
            "Wrong Web inventory",
        )
        evidence[group] = dict(
            scope="python-source" if group == "B" else "rust-binary",
            run=row["run"],
            web=row["frontendSha256"],
            served=served,
        )
        if group != "B":
            evidence[group]["binary"] = row["binarySha256"]
    return dict(number=NUMBER, batch=BATCH, pins=PINS, groups=evidence, tools=groups.tools())


def bind(matrix):
    published = reviewed()
    source = context(matrix, PINS)
    version, selected, freeze = source
    require(
        all(version[key] == published[key] for key in ("batch", "branches", "framework"))
        and selected == published["sources"]
        and freeze == {k: published[k] for k in ("batch", "versions", "snapshot")},
        "Resume only on the fixed 010 assembly",
    )
    targets = {}
    for group in "ABCD":
        target, proof = checked_group(matrix, source, group)
        require(
            proof == published["groups"][group] and tls_files(target / "frontend/dist") == WEB[group],
            "Wrong profile or served assets",
        )
        if group in "CD":
            require(digest(target / "backend/codex-rc") == proof["binarySha256"], "Changed Rust executable")
        if group != "A":
            targets[group] = target
    return targets, common(published)


def prepare_a(temp, target, version, group, matrix, browsers):
    """Use the same offline namespace and staged npm ci as B/C/D for A as well."""
    require(
        group == "A" and version == checked(matrix / "versions.json"), "Unexpected input to A preparation"
    )
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", ROOT, matrix, browsers, Path(sys.prefix)):
        cmd.extend(["--ro-bind", path, path])
    cmd += ["--tmpfs", "/etc/ssh", "--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev"]
    cmd += ["--bind", temp, temp, "--chdir", ROOT, "--", sys.executable, "-EsB", "-c", groups.STAGE]
    with (temp.parent / "A-prepare.log").open("xb") as log:
        subprocess.run(
            [*cmd, temp, target, matrix, browsers, group],
            check=True,
            env=dict(PATH="/usr/bin:/bin", HOME="/tmp", TMPDIR="/tmp", LANG="C.UTF-8"),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    return temp / "src", None


def driver(task):
    require(task in TASKS, "Unexpected probe")
    hashes = scripts()
    name = TASKS[task]
    spec = spec_from_file_location("_candidate_" + name, TOOLS / (name + ".py"))
    lab = module_from_spec(spec)
    spec.loader.exec_module(lab)
    if task == "completion-groups":
        lab.bind = bind
    else:
        lab.paired = SimpleNamespace(**vars(paired))
        lab.paired.prepare = prepare_a
        if task == "regenerate-check":
            lab.MATRICES = {NUMBER: MATRIX}
            require(lab.metadata(NUMBER)["tools"] == hashes[task], "Unexpected plan observer")
    return lab


def run(args):
    os.umask(0o077)
    require(
        __debug__ and os.geteuid() and sys.prefix != sys.base_prefix,
        "Use an unprivileged isolated virtual environment",
    )
    folder = args.folder.absolute()
    matrix = args.matrix.resolve(strict=True)
    browsers = args.browsers.resolve(strict=True)
    require(
        folder.resolve() == folder
        and not folder.exists()
        and not any(folder.is_relative_to(p) for p in (ROOT, matrix, browsers, sys.prefix))
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Use a fresh folder below a private directory",
    )
    bind(matrix)
    lab = driver(args.task)
    profiles = args.profiles
    require(not profiles or len(profiles) == len(set(profiles)), "Repeated profile")
    params = SimpleNamespace(folder=folder, output=folder, matrix=matrix, browsers=browsers, batch=NUMBER)
    if args.task == "completion-groups":
        require(not profiles or set(profiles) <= set(groups.PROFILES), "Unknown B/C/D retry")
        params.profiles = profiles or groups.PROFILES
    elif args.task == "completion":
        require(
            not profiles or len(profiles) == 1 and profiles[0].startswith("A-"),
            "One failed A profile per replay",
        )
        params.engines = paired.ENGINES
        params.views = groups.VIEWS
        if profiles:
            _, engine, view = profiles[0].split("-")
            require(engine in params.engines and view in params.views, "Unknown A profile")
            params.engines = (engine,)
            params.views = (view,)
    else:
        require(not profiles, "Always preserve both plan variants together")
    code = lab.run(params)
    scripts()
    return code


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("task", choices=TASKS)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    parser.add_argument("--profiles", nargs="+", help="Selected failed profiles only, e.g. C-webkit-touch")
    raise SystemExit(run(parser.parse_args()))
