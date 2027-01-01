"""Reproduce Rust baseline snapshots from Git and verify their one-way merges."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
INITIAL_PROOF = ROOT / "docs/progress/backend-baseline.json"
REFRESH_PROOF = ROOT / "docs/progress/backend-baseline-refresh.json"
LATEST_PROOF = ROOT / "scripts/rust-baseline-023.json"
LATEST = "2ab9702431b708f46ea636a9225fc4d8af698f6a"
LATEST_PARENT = "88d696373509d1313266deb1576d411cc8147d1c"
LATEST_MERGE = "91cf81e924222880cfd029ad847a41cbb21c6619"
PROOF = ROOT / "scripts/rust-baseline-019.json"
MAIN = "100b6b2e1348b8da89b2a4f709374295dc417a88"
MAIN_PARENT = "4bf656ee91ca9a513c20f7b87016150f908f1024"
MAIN_MERGE = "360fdc31871a7636568d6c8374f3cca6508ae89c"
RULES_PROOF = ROOT / "scripts/rust-baseline-017.json"
RULES = "8e1e7347c34440738a87baf6ce4a6781f71cebd7"
RULES_PARENT = "4ee159d2b91c86ab26d6c8c67884bc291878216b"
RULES_MERGE = "e38585db0dcb56a7fd87b153b0f632f25ec4a290"
BACKEND = "dc3b2d55a05ae1e7d5e245beead5f465daf20618"
INITIAL = "e31dde2249a107a20e47bc8c76e585458bb7c596"
INITIAL_MERGE = "767bfc8a187102256857da8024b1d94e0085a838"
INITIAL_REVIEW = "61ff1bda8dcb97b4fb0ab5f3fad53145daebbb3f"
REFRESH_MERGE = "ee2ec1213ee0b5d19d8e3239b5df1cf6db442c47"
REFRESH = "315a1e8b986f4692015035fe19a591ed0c86f46a"
LEGACY = "96bfb9827022a14cb3f346e90b5b1b418ddf2cd9"
LEGACY_PRODUCT = "ee625a36f66970bac240df47b4d9909e194d5e2a"
INITIAL_TOOL = "65a778f01c9627ab369b6325611b504f725024040dba5c978ac83b027a89b4c4"
TOOL = "ae5d17509367544061f9fee72266a2ba66e41a46b4a45afe963d9c92f6027595"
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


def tool_for(commit):
    """A retry on an old checkout must keep its original tool and receipts."""
    require(re.fullmatch("[0-9a-f]{40}", commit), "Expected a full commit ID")
    git("merge-base", "--is-ancestor", INITIAL_MERGE, commit)
    if git("merge-base", REFRESH_MERGE, commit).decode().strip() == REFRESH_MERGE:
        return TOOL
    git("merge-base", "--is-ancestor", commit, INITIAL_REVIEW)
    return INITIAL_TOOL


def inputs(rev, paths, files):
    return {
        "tree": git("rev-parse", rev + "^{tree}").decode().strip(),
        "directories": {p: tree(rev, p) for p in paths},
        "sha256": {p: sha(rev, p) for p in files},
    }


def upstream(rev, tool, extra=()):
    require(sha(rev, "devtool") == tool, "Unexpected Devtool digest")
    require(git("ls-tree", rev, "devtool").startswith(b"100755 blob "), "Bad Devtool mode")
    require(git("show", rev + ":devtool.sha256").decode().strip() == tool + "  devtool", "Bad digest file")
    return inputs(
        rev, ("frontend", "backend", "tests", "scripts/build", "docs/product-inventory"), LOCKS + extra
    )


def initial_record():
    require(git("merge-base", BACKEND, INITIAL).decode().strip() == LEGACY, "Unexpected merge base")
    unchanged(
        LEGACY_PRODUCT, BACKEND, ("frontend", "backend", "tests", "docs/api-v2.json", "docs/events-v2.json")
    )
    unchanged(LEGACY, BACKEND, ("docs/product-inventory",))
    return {
        "mergeBase": LEGACY,
        "oldProduct": LEGACY_PRODUCT,
        "devtoolSha256": INITIAL_TOOL,
        "sources": {
            BACKEND: inputs(BACKEND, ("rust", "docs/product-inventory"), BRANCH + LOCKS),
            INITIAL: upstream(INITIAL, INITIAL_TOOL),
        },
    }


def record():
    require(git("merge-base", INITIAL_REVIEW, REFRESH).decode().strip() == INITIAL, "Unexpected refresh base")
    unchanged(INITIAL, REFRESH, ("frontend", "backend", *LOCKS))
    return {
        "mergeBase": INITIAL,
        "devtoolSha256": TOOL,
        "sources": {
            INITIAL_REVIEW: inputs(
                INITIAL_REVIEW, ("rust",), BRANCH + ("docs/progress/backend-baseline.json",)
            ),
            REFRESH: upstream(REFRESH, TOOL, ("docs/product-inventory/features/F24.jsonl",)),
        },
    }


def validate_merge(merge, first_parent):
    for rev in (merge, first_parent):
        require(re.fullmatch("[0-9a-f]{40}", rev), "Expected full commit IDs")
    parents = git("show", "-s", "--format=%P", merge).decode().split()
    require(parents == [first_parent, INITIAL], "Expected backend then main parents")
    git("merge-base", "--is-ancestor", BACKEND, first_parent)
    git("merge-base", "--is-ancestor", merge, "HEAD")
    unchanged(BACKEND, first_parent, ("rust", *BRANCH))
    unchanged(first_parent, merge, ("rust", *BRANCH))
    unchanged(INITIAL, merge, SHARED)
    unchanged(INITIAL, INITIAL_REVIEW, SHARED)


def validate_refresh():
    parents = git("show", "-s", "--format=%P", REFRESH_MERGE).decode().split()
    require(parents == [INITIAL_REVIEW, REFRESH], "Unexpected refresh parents")
    git("merge-base", "--is-ancestor", INITIAL_MERGE, INITIAL_REVIEW)
    git("merge-base", "--is-ancestor", REFRESH_MERGE, "HEAD")
    unchanged(INITIAL_REVIEW, REFRESH_MERGE, ("rust", *BRANCH))
    unchanged(REFRESH, REFRESH_MERGE, SHARED)
    unchanged(REFRESH, RULES_PARENT, SHARED)


def catalog_record(previous, parent, catalog):
    require(git("merge-base", parent, catalog).decode().strip() == previous, "Unexpected catalog base")
    return {
        "mergeBase": previous,
        "devtoolSha256": TOOL,
        "sources": {
            parent: inputs(parent, ("rust",), BRANCH),
            catalog: upstream(
                catalog,
                TOOL,
                (
                    "docs/product-inventory/features/F24.jsonl",
                    "docs/product-inventory/contracts/web.jsonl",
                    "docs/product-inventory/gaps/tasks.jsonl",
                ),
            ),
        },
    }


def validate_rules():
    # Each catalog governs the shared inputs until the next one-way merge.
    for previous, parent, catalog, merge, end in (
        (REFRESH_MERGE, RULES_PARENT, RULES, RULES_MERGE, MAIN_PARENT),
        (RULES_MERGE, MAIN_PARENT, MAIN, MAIN_MERGE, LATEST_PARENT),
        (MAIN_MERGE, LATEST_PARENT, LATEST, LATEST_MERGE, "HEAD"),
    ):
        parents = git("show", "-s", "--format=%P", merge).decode().split()
        require(parents == [parent, catalog], f"Unexpected {catalog[:8]} parents")
        git("merge-base", "--is-ancestor", previous, parent)
        git("merge-base", "--is-ancestor", merge, "HEAD")
        unchanged(parent, merge, ("rust", *BRANCH))
        unchanged(catalog, merge, SHARED)
        unchanged(catalog, end, SHARED)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--print-inputs", action="store_true")
    options.add_argument("--merge", nargs=2, metavar=("MERGE", "BACKEND_PARENT"))
    args = parser.parse_args()
    try:
        require(initial_record() == json.loads(INITIAL_PROOF.read_bytes()), "Initial baseline mismatch")
        require(record() == json.loads(REFRESH_PROOF.read_bytes()), "Frozen refresh mismatch")
        rules = catalog_record(REFRESH, RULES_PARENT, RULES)
        require(rules == json.loads(RULES_PROOF.read_bytes()), "Frozen 017 baseline mismatch")
        previous = catalog_record(RULES, MAIN_PARENT, MAIN)
        require(previous == json.loads(PROOF.read_bytes()), "Frozen 019 baseline mismatch")
        evidence = catalog_record(MAIN, LATEST_PARENT, LATEST)
        if args.print_inputs:
            print(json.dumps(evidence, indent=2, sort_keys=True))
            return
        require(evidence == json.loads(LATEST_PROOF.read_bytes()), "Frozen 023 baseline mismatch")
        if args.merge:
            validate_merge(*args.merge)
            require(args.merge[0] == INITIAL_MERGE, "Expected original merge commit")
            validate_refresh()
            validate_rules()
        print("Verified all baseline inputs" + (" and one-way merges" if args.merge else ""))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
