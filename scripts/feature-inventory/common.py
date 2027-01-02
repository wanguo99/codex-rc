"""Inventory always reads the two pinned Git trees. No checkout or working tree edits."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DOC = ROOT / "docs/feature-inventory"
WORK = ROOT / ".local/feature-inventory"
BASE = json.loads((DOC / "baseline.json").read_text(encoding="utf-8"))
GIT_ENV = {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "", "GIT_NO_REPLACE_OBJECTS": "1"}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, env=GIT_ENV).decode("utf-8").strip()


def write_json(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read(path):
    return path.read_text(encoding="utf-8")


def require(check, message):
    if not check:
        raise ValueError(message)


def files(sha):
    result = {}
    for line in git("ls-tree", "-r", "-z", sha).strip("\0").split("\0"):
        header, path = line.split("\t", 1)
        mode, kind, digest = header.split()
        require(kind == "blob" and mode in {"100644", "100755"}, f"Review special entry {path}")
        result[path] = digest
    return result


def snapshot(ref):
    sha = BASE[ref]
    require(re.fullmatch("[a-f0-9]{40}", sha), "Use a full pinned commit")
    db = files(sha)
    root = WORK / sha
    if not root.exists():
        WORK.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=WORK) as name:
            path = Path(name) / "tree"
            path.mkdir()
            with subprocess.Popen(
                ["git", "archive", sha], cwd=ROOT, stdout=subprocess.PIPE, env=GIT_ENV
            ) as proc:
                with tarfile.open(fileobj=proc.stdout, mode="r|") as data:
                    data.extractall(path, filter="data")
                require(proc.wait() == 0, "git archive failed")
            path.rename(root)
    for key, digest in db.items():
        path = root / key
        b = path.read_bytes()
        actual = hashlib.sha1(f"blob {len(b)}\0".encode() + b, usedforsecurity=False).hexdigest()
        require(actual == digest and not path.is_symlink(), f"Snapshot changed: {key}")
    return root, db


if __name__ == "__main__":
    for branch in ("main", "rust"):
        path, tree = snapshot(branch)
        print(branch, path.name, len(tree), "verified blobs")
