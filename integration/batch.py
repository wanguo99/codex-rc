"""Freeze already fetched remote commits. Replay only the recorded integration framework."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests/build"))
from prepare_matrix import PINS, git, main, oid, read_pins, require

INT = "feature/rust-rc-integration"
FE = "feature/rust-rc-frontend"
BE = "feature/rust-rc-backend"
SHARED = (
    "frontend",
    "backend",
    "docs/product-inventory",
    "docs/api-v2.json",
    "docs/events-v2.json",
    "configs/build",
    "tests/build",
    "scripts/build",
    "devtool",
    "devtool.sha256",
)


def heads():
    """Never fetch, merge or check out a developer's worktree."""
    refs = {f"refs/remotes/origin/{branch}": branch for branch in PINS}
    lines = git(ROOT, "for-each-ref", "--format=%(refname) %(objectname)", *refs).decode().splitlines()
    values = {refs[name]: sha for name, sha in map(str.split, lines) if name in refs}
    require(values.keys() == PINS.keys(), "Fetch all four origin branches first")
    return values


def ancestor(old, new):
    try:
        git(ROOT, "merge-base", "--is-ancestor", old, new)
    except subprocess.CalledProcessError as error:
        if error.returncode == 1:
            raise ValueError(f"Not a fast-forward: {old} -> {new}. Review the new baseline.") from None
        raise


def validate(pins):
    for sha in pins.values():
        require(oid(ROOT, sha + "^{commit}") == sha, "Expected commit, not tag")
    ancestor(pins["main"], pins[INT])
    drift = git(ROOT, "diff", "--name-only", pins["main"], pins[INT], "--", *SHARED)
    require(not drift, "Integration and pinned main differ in shared inputs: " + drift.decode())
    for branch, source, future in ((FE, "rust-frontend", None), (BE, "rust", "rust-backend")):
        paths = git(ROOT, "ls-tree", "--name-only", pins[branch], "--", source, *([future] if future else []))
        require(paths.decode().splitlines() == [source], f"Review source layout for {branch}")
        require(git(ROOT, "cat-file", "-t", pins[branch] + ":" + source) == b"tree\n", "Expected a tree")


def groups(branch, path):
    """Conservative minimum for triage. Formal acceptance always runs all four."""
    if path.startswith(("docs/api-v2", "docs/events-v2", "docs/product-inventory/")):
        return "ABCD"
    if path.startswith(
        ("docs/progress/", "docs/issues/", "docs/acceptance/", "docs/comparison/", "integration/batches/")
    ):
        return ""
    if branch == FE:
        return "BD"
    if branch == BE:
        return "CD"
    if branch in ("main", INT):
        return {"frontend": "AC", "backend": "AB", "rust-frontend": "BD", "rust": "CD"}.get(
            path.partition("/")[0], "ABCD"
        )
    return "ABCD"


def changes(before, after):
    report = {}
    for name, new in after.items():
        old = before[name]
        if old == new:
            continue
        ancestor(old, new)
        paths = git(ROOT, "diff", "--no-renames", "--name-only", "-z", old, new, "--").split(b"\0")[:-1]
        files = [os.fsdecode(p) for p in paths]
        affected = sorted({group for p in files for group in groups(name, p)})
        report[name] = dict(before=old, after=new, files=files, review=affected)
    return report


def pin(destination, current):
    validate(current)
    require(heads() == current, "Remote-tracking references changed during freeze")
    with destination.open("x") as output:
        print(json.dumps(current, sort_keys=True, indent=2), file=output)


@contextmanager
def controller(pins):
    """Use a disposable checkout so later commits cannot alter an earlier replay."""
    validate(pins)
    with tempfile.TemporaryDirectory(prefix="rc-controller-") as private:
        folder = Path(private).resolve()
        git(folder, "init", "-q", "--template=")
        git(
            folder,
            "fetch",
            "-q",
            "--no-tags",
            "--no-write-fetch-head",
            str(ROOT),
            *(f"{sha}:refs/matrix/{branch}" for branch, sha in pins.items()),
        )
        git(folder, "checkout", "-q", "--detach", pins[INT])
        yield folder


def replay(action, pins, target):
    target = target.absolute()
    require(target == target.resolve(), "Use a real directory without symlinks")
    require(
        not target.is_relative_to(ROOT) or target.is_relative_to(ROOT / ".local"),
        "Keep matrix copies outside the repository or under .local/",
    )
    with controller(pins) as driver:
        # Store a private copy of the exact validated values, never re-read a moving reference.
        manifest = driver / ".git/pins.json"
        manifest.write_text(json.dumps(pins))
        subprocess.run(
            [sys.executable, "-EsB", f"tests/build/{action}_matrix.py", str(target), "--pins", str(manifest)],
            cwd=driver,
            check=True,
        )


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="action", required=True)
    new = cmds.add_parser("pin", help="record the four origin/* tracking refs in a new file")
    new.add_argument("file", type=Path)
    new.add_argument("--previous", type=Path)
    compare = cmds.add_parser("changes", help="review new remote-tracking commits since a batch")
    compare.add_argument("file", type=Path)
    compare.add_argument("--next", type=Path)
    for action in ("prepare", "verify"):
        command = cmds.add_parser(action)
        command.add_argument("file", type=Path)
        command.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.action == "pin":
        current = heads()
        if args.previous:
            print(json.dumps(changes(read_pins(args.previous), current), indent=2))
        pin(args.file, current)
    elif args.action == "changes":
        new = read_pins(args.next) if args.next else heads()
        print(json.dumps(changes(read_pins(args.file), new), indent=2, ensure_ascii=False))
    else:
        replay(args.action, read_pins(args.file), args.directory)


if __name__ == "__main__":
    main(cli)
