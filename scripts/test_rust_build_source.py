"""F24-094. Disposable clone. No network, no configured publisher or candidate handoff."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from rust_build_source import digest, load, stage, validate

ROOT = Path(__file__).resolve().parents[1]


def check(condition, label):
    if not condition:
        raise AssertionError(label)


def run(tree, *args, failure=None, **environment):
    result = subprocess.run(
        args,
        cwd=tree,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=60,
        env={**os.environ, **environment},
    )
    if failure is None:
        check(result.returncode == 0, "fixture command failed")
    else:
        check(result.returncode != 0 and failure.encode() in result.stderr, failure)
    return result.stdout.decode().strip()


def reject(fn, *args):
    try:
        fn(*args)
    except (OSError, ValueError):
        return
    raise AssertionError("bad predecessor accepted")


def exercise(tree, root, previous):
    command = ["bash", "scripts/container-build-rust.sh"]
    source = run(tree, "git", "rev-parse", "HEAD")
    check(run(tree, "git", "status", "--porcelain") == "", "unclean clone")
    run(tree, *command, "unsupported", failure="usage:")
    run(tree, *command, "build", "extra", failure="Expected one build mode")
    out = root / "exists"
    out.mkdir()
    stamp = out / "keep"
    stamp.write_text("unchanged")
    link = root / "dangling"
    link.symlink_to(root / "absent")
    for mode in ("build", "update", "package"):
        for path in (out, link):
            run(tree, *command, mode, OUT=str(path), failure="Output already exists")
    check(
        stamp.read_text() == "unchanged" and link.is_symlink() and not link.exists(),
        "touched existing output",
    )

    # The predecessor comes exclusively from a verified, separate candidate.
    prior = root / "staged"
    stage(previous, prior, source)
    check(digest(prior / "codex-rc") == digest(previous), "different staged executable")
    report = load(previous.with_name("package-info.json"))
    commit = report["rustCommit"]
    reject(stage, previous, root / "same", commit)
    reject(validate, {**report, "webCommit": source}, commit, "build")
    reject(validate, report, commit, "test")
    reject(validate, {**report, "arch": "arm"}, commit, report["buildProfile"])
    other = root / "changed"
    other.mkdir()
    for name in ("codex-rc", "package-info.json", "build-evidence.json"):
        shutil.copyfile(previous.with_name(name), other / name)
    exe = other / "codex-rc"
    with exe.open("ab") as output:
        output.write(b"x")
    reject(stage, exe, root / "digest", source)
    meta = other / "package-info.json"
    meta.write_text(json.dumps({**report, "rustCommit": source}))
    reject(stage, exe, root / "report", source)
    symlink = root / "codex-rc"
    symlink.symlink_to(previous)
    reject(stage, symlink, root / "alias", source)

    # Exercise both sides of the index independently. Do not touch the caller's tree.
    manifest = tree / "rust/Cargo.toml"
    manifest.write_text(manifest.read_text() + "\n")
    for staged in (False, True):
        if staged:
            run(tree, "git", "add", "--", "rust/Cargo.toml")
        for mode in ("test", "dev", "build", "package", "update"):
            run(tree, *command, mode, OUT=str(root / "refused"), failure="Commit tracked changes")
        check(not (root / "refused").exists(), "dirty build emitted output")
    print("PASS output checks, staged and unstaged changes, binding and predecessor refusals")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--previous", type=Path, required=True)
    args = parser.parse_args()
    previous = args.previous.absolute()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        tree = root / "source"
        run(
            root,
            "git",
            "clone",
            "--no-hardlinks",
            "--single-branch",
            "--no-tags",
            "--branch",
            "feature/rust-rc-backend",
            str(ROOT),
            str(tree),
        )
        exercise(tree, root, previous)
