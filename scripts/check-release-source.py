"""Compare an anonymous GitHub source download with the exact candidate Git tree."""

import argparse
import hashlib
import re
import subprocess
import tarfile
from pathlib import Path


def verify(archive: Path, commit: str, repo: Path) -> int:
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Expected a full Git commit ID")
    tree = subprocess.check_output(["git", "ls-tree", "-rlz", commit], cwd=repo)
    expected = {}
    for row in tree.rstrip(b"\0").split(b"\0"):
        fields, name = row.split(b"\t", 1)
        mode, kind, oid, size = fields.decode().split()
        if kind != "blob" or mode not in {"100644", "100755"}:
            raise ValueError("Review source delivery for links or submodules")
        expected[f"codex-rc-{commit}/{name.decode()}"] = (mode == "100755", oid, int(size))
    count = len(expected)
    with tarfile.open(archive, "r|gz") as package:
        for item in package:
            if item.isdir():
                continue
            if not item.isfile() or item.sparse or item.name not in expected:
                raise ValueError("Unexpected or duplicate source member")
            executable, oid, size = expected.pop(item.name)
            if item.size != size or bool(item.mode & 0o100) != executable:
                raise ValueError("Source member size or executable flag differs")
            # Compare against the repository's Git blob ID, not an archive supplied checksum.
            digest = hashlib.sha1(f"blob {size}\0".encode(), usedforsecurity=False)
            with package.extractfile(item) as stream:
                while chunk := stream.read(65536):
                    digest.update(chunk)
            if digest.hexdigest() != oid:
                raise ValueError("Source member content differs")
    if expected:
        raise ValueError(f"Missing {len(expected)} source files")
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("commit")
    args = parser.parse_args()
    print("Verified source files:", verify(args.archive, args.commit, Path(__file__).resolve().parents[1]))
