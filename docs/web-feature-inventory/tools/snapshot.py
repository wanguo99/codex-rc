"""Export only the fixed Git tree. Never consume a developer's other worktree."""

import argparse
import hashlib
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

BASE = "462e8e2207b156f41b6f9bef44c13a683e8217d3"
ROOT = Path(__file__).resolve().parents[3]
BOOK = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def manifest():
    entries = {}
    for record in git("ls-tree", "-rz", BASE).split(b"\0"):
        if not record:
            continue
        head, name = record.split(b"\t", 1)
        mode, kind, oid = head.split()
        if kind != b"blob" or mode not in {b"100644", b"100755"}:
            raise ValueError(record)
        entries[name.decode()] = oid.decode()
    return entries


def verify(root, run=False):
    files = manifest()
    for path, oid in files.items():
        f = root / path
        if f.is_symlink() or not f.is_file():
            raise ValueError(f"Missing or linked file {path}")
        data = f.read_bytes()
        # Git's native blob object format.
        if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != oid:
            raise ValueError(f"Changed tracked file {path}")
    if not run:
        observed = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
        if observed != set(files):
            raise ValueError(f"Unexpected files {observed ^ set(files)}")
    return files


def prepare(dest=None):
    if dest is None:
        parent = ROOT / ".local"
        parent.mkdir(exist_ok=True)
        dest = Path(tempfile.mkdtemp(prefix="web-inventory.", dir=parent))
    else:
        dest = dest.resolve()
        dest.mkdir(mode=0o700, parents=True, exist_ok=True)
        if any(dest.iterdir()) or dest.stat().st_mode & 0o077:
            raise ValueError("Use a fresh private directory")
    base = dest / "original"
    base.mkdir(mode=0o700)
    with tempfile.TemporaryFile() as data:
        subprocess.run(["git", "archive", "--format=tar", BASE], cwd=ROOT, stdout=data, check=True)
        data.seek(0)
        with tarfile.open(fileobj=data) as archive:
            archive.extractall(base, filter="data")
    verify(base)
    shutil.copytree(base, dest / "run")
    shutil.copytree(base / "frontend", dest / "remaining" / "frontend")
    (dest / "base").write_text(BASE + "\n")
    return dest


def check_area(path):
    root = Path(path).resolve()
    if (root / "base").read_text().strip() != BASE:
        raise ValueError("Unknown working area")
    for d in ("original", "run", "remaining"):
        if (root / d).is_symlink() or not (root / d).is_dir():
            raise ValueError(f"Invalid directory {d}")
    verify(root / "original")
    verify(root / "run", run=True)
    return root


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path)
    print(prepare(parser.parse_args().directory))
