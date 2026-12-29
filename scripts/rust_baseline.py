"""Reproduce BASE-01 from committed Git objects and verify the one-way merge."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "docs/progress/backend-baseline.json"
BACKEND = "dc3b2d55a05ae1e7d5e245beead5f465daf20618"
MAIN = "e31dde2249a107a20e47bc8c76e585458bb7c596"
LEGACY = "96bfb9827022a14cb3f346e90b5b1b418ddf2cd9"
LEGACY_PRODUCT = "ee625a36f66970bac240df47b4d9909e194d5e2a"
TOOL = "65a778f01c9627ab369b6325611b504f725024040dba5c978ac83b027a89b4c4"
SHARED = (
    "frontend",
    "backend",
    "tests",
    "docs/product-inventory",
    "docs/api-v2.json",
    "docs/events-v2.json",
    "scripts/build",
    "devtool",
    "devtool.sha256",
    "configs/build/build-baseline.toml",
    "configs/build/config-origin-backend-origin-frontend.toml",
    ".github/workflows",
    "packaging/builder",
    "requirements.lock",
    "requirements-dev.txt",
    "requirements-test.txt",
    "requirements-package-probe.txt",
)
LOCKS = (
    "frontend/package-lock.json",
    "frontend/package.json",
    "requirements.lock",
    "requirements-dev.txt",
    "requirements-test.txt",
    "requirements-package-probe.txt",
    "docs/api-v2.json",
    "docs/events-v2.json",
)
BRANCH = ("rust/Cargo.toml", "rust/Cargo.lock", "docs/progress/backend.jsonl")


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(rev, path):
    return hashlib.sha256(git("show", f"{rev}:{path}")).hexdigest()


def tree(rev, path):
    return git("rev-parse", "--verify", f"{rev}:{path}").decode().strip()


def unchanged(source, revision, paths):
    diff = git("diff", "--no-renames", "--name-only", source, revision, "--", *paths).decode().splitlines()
    require(not diff, f"Changed input from {source[:8]}: {', '.join(diff[:5])}")


def record():
    require(git("merge-base", BACKEND, MAIN).decode().strip() == LEGACY, "Unexpected merge base")
    unchanged(
        LEGACY_PRODUCT, BACKEND, ("frontend", "backend", "tests", "docs/api-v2.json", "docs/events-v2.json")
    )
    unchanged(LEGACY, BACKEND, ("docs/product-inventory",))
    require(sha(MAIN, "devtool") == TOOL, "Unexpected Devtool digest")
    require(git("ls-tree", MAIN, "devtool").startswith(b"100755 blob "), "Bad Devtool mode")
    require(git("show", MAIN + ":devtool.sha256").decode().strip() == TOOL + "  devtool", "Bad digest file")
    return {
        "mergeBase": LEGACY,
        "oldProduct": LEGACY_PRODUCT,
        "devtoolSha256": TOOL,
        "sources": {
            rev: {
                "tree": git("rev-parse", rev + "^{tree}").decode().strip(),
                "directories": {p: tree(rev, p) for p in paths},
                "sha256": {p: sha(rev, p) for p in files},
            }
            for rev, paths, files in (
                (BACKEND, ("rust", "docs/product-inventory"), BRANCH + LOCKS),
                (MAIN, ("frontend", "backend", "tests", "scripts/build", "docs/product-inventory"), LOCKS),
            )
        },
    }


def validate_merge(merge, first_parent):
    for rev in (merge, first_parent):
        require(re.fullmatch("[0-9a-f]{40}", rev), "Expected full commit IDs")
    parents = git("show", "-s", "--format=%P", merge).decode().split()
    require(parents == [first_parent, MAIN], "Expected backend then main parents")
    git("merge-base", "--is-ancestor", BACKEND, first_parent)
    git("merge-base", "--is-ancestor", merge, "HEAD")
    unchanged(BACKEND, first_parent, ("rust", *BRANCH))
    unchanged(first_parent, merge, ("rust", *BRANCH))
    unchanged(MAIN, merge, SHARED)
    unchanged(MAIN, "HEAD", SHARED)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--print-inputs", action="store_true")
    options.add_argument("--merge", nargs=2, metavar=("MERGE", "BACKEND_PARENT"))
    args = parser.parse_args()
    try:
        evidence = record()
        if args.print_inputs:
            print(json.dumps(evidence, indent=2, sort_keys=True))
            return
        require(evidence == json.loads(PROOF.read_bytes()), "Frozen baseline mismatch")
        if args.merge:
            validate_merge(*args.merge)
        print("Verified baseline inputs" + (" and one-way merge" if args.merge else ""))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
