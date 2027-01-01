"""Create a disposable four-profile checkout from the locally available, pinned Git objects.

The only build commands are Devtool's own. Never change the caller's index, worktree or remotes.
"""

import argparse
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.build.common import digest, git, key, main, private, require, write
from scripts.build.snapshot import BASE, DEVTOOL_VERSION, PRIVATE, SKIP, entries, revision, sources

# The versioned paths are part of the freeze. Never fall back to another directory.
INITIAL = {
    "main": "9b68fa976d734ff71ae3ac42d74d9a41b14510c9",
    "feature/rust-rc-frontend": "013b64c14359afa1ff67cc3f2345e66a95a7ade4",
    "feature/rust-rc-backend": "881b641535ea74a2ae56984523a57f6215a8bd6a",
    "feature/rust-rc-integration": "7453d0999a579c863c1e6adebfe634b8da41f6d1",
}
PINS = INITIAL | {
    "feature/rust-rc-frontend": "99fd38f2f90c1b44c221c111d4226b2396a065aa",
    "feature/rust-rc-backend": "fef1c5b30a72c48c1f9bdd9f977fe927942c9746",
}
SOURCES = {
    "backend": ("main", "backend"),
    "frontend": ("main", "frontend"),
    "rust-frontend": ("feature/rust-rc-frontend", "rust-frontend"),
    "rust-backend": ("feature/rust-rc-backend", "rust"),
}


def read_pins(path):
    """Only explicit, complete commit IDs from an independently supplied file."""
    if path is None:
        return None

    def branches(pairs):
        require(len(dict(pairs)) == len(pairs), "Duplicate matrix branch")
        return dict(pairs)

    require(path.is_file() and not path.is_symlink(), "Expected a regular matrix pins file")
    values = json.loads(path.read_bytes(), object_pairs_hook=branches)
    require(
        isinstance(values, dict) and values.keys() == PINS.keys(), "Expected exactly four matrix branches"
    )
    require(
        all(isinstance(sha, str) and BASE.fullmatch(sha) for sha in values.values()),
        "Matrix inputs must be full Git commit IDs",
    )
    return values


def mapping(original, pins=None):
    if pins is not None:
        require(not original, "Explicit pins require the current source layout")
        return pins, SOURCES
    if original:
        return INITIAL, SOURCES | {"rust-frontend": ("feature/rust-rc-frontend", "frontend")}
    return PINS, SOURCES


PROFILES = {
    "A": "config-origin-backend-origin-frontend",
    "B": "config-origin-backend-rust-frontend",
    "C": "config-rust-backend-origin-frontend",
    "D": "config-rust-backend-rust-frontend",
}
TRIAL_PROFILES = tuple(PROFILES[group] + ".toml" for group in "BCD")
LEGACY_JOB = "scripts/container-job.sh"
DEVTOOL_LAYOUT = (
    "scripts/build/web-tests.sh",
    "configs/build/build-baseline.toml",
    f"configs/build/{PROFILES['A']}.toml",
    f"configs/build/{PROFILES['C']}.toml",
)
FIXTURES = {
    "frontend": ("scripts/frontend_acceptance",),
    "backend": (
        "examples/rust-rc.toml",
        "scripts/export-rust-schema.py",
        "scripts/rust_cli.py",
        "scripts/rust_contract.py",
        "scripts/rust_fixture.py",
        "scripts/rust_quality.py",
        "scripts/test_rust_quality.py",
        # The quality tests inspect the historical task list and exercise two preflight failures.
        LEGACY_JOB,
        "scripts/verify-rust-quality.sh",
        "scripts/rust_scratch.sh",
    ),
}


def fixture_paths(initial):
    if initial:
        return FIXTURES
    return FIXTURES | {
        "frontend": (*FIXTURES["frontend"], "scripts/frontend_artifacts.py", "scripts/fixtures/windows.ps1"),
        "backend": (
            *FIXTURES["backend"],
            "docs/rust-rc-linux.md",
            "examples/rust-rc.service",
            "scripts/rust_linux_candidate.py",
            "scripts/test_rust_release_probe.py",
        ),
    }


LOCKS = (
    "requirements.lock",
    "requirements-dev.txt",
    "requirements-test.txt",
    "requirements-package-probe.txt",
    "frontend/package.json",
    "frontend/package-lock.json",
    "rust-frontend/package.json",
    "rust-frontend/package-lock.json",
    "rust-backend/Cargo.toml",
    "rust-backend/Cargo.lock",
)


def oid(repo, ref):
    return git(repo, "rev-parse", "--verify", ref).decode().strip()


def extract(repo, ref, destination, paths=()):
    """Extract regular files only, preserving Git's executable bit and source-relative names."""
    archive = git(repo, "archive", "--format=tar", ref, "--", *paths)
    with tarfile.open(fileobj=io.BytesIO(archive)) as contents:
        for item in contents:
            path = Path(item.name)
            require(
                not path.is_absolute()
                and ".." not in path.parts
                and not SKIP.intersection(path.parts)
                and not any(PRIVATE.search(part) for part in path.parts),
                "Unsafe fixture path",
            )
            if item.isdir():
                continue
            require(
                item.isfile() and (not paths or any(path.is_relative_to(p) for p in paths)),
                "Unexpected fixture member",
            )
            target = destination / path
            target.parent.mkdir(parents=True, exist_ok=True)
            require(target.resolve() == target, "Linked fixture path")
            with contents.extractfile(item) as src, target.open("xb") as out:
                shutil.copyfileobj(src, out)
            target.chmod(0o700 if item.mode & 0o100 else 0o600)


def inputs(root):
    return {p.as_posix(): [digest(root / p), bool(info[2] & 0o100)] for p, info in entries(root)}


def tracked(root, commit, *paths):
    for line in git(root, "ls-tree", "-rz", commit, "--", *paths).split(b"\0")[:-1]:
        meta, path = line.split(b"\t", 1)
        mode, kind, blob = meta.decode().split()
        require(kind == "blob" and mode in ("100644", "100755"), "Invalid matrix input")
        yield os.fsdecode(path), (blob, mode == "100755")


def matrix_fixtures(root, pins, original):
    """Select quality fixtures from the pinned backend tree, never from the caller's checkout."""
    paths = fixture_paths(original)
    if original:
        return paths
    backend = pins["feature/rust-rc-backend"]
    present = {name for name, _ in tracked(root, backend, LEGACY_JOB, *DEVTOOL_LAYOUT)}
    if present == {LEGACY_JOB}:
        return paths
    require(present == set(DEVTOOL_LAYOUT), "Incomplete or mixed backend build layout")
    # The synced quality suite exercises the framework's actual tasks and C profile.
    return paths | {"backend": tuple(name for name in paths["backend"] if name != LEGACY_JOB)}


def layout(root, version, files):
    """Check all inputs outside the four product trees, including every fixture."""

    def auxiliary(name):
        return name.split("/", 1)[0] not in SOURCES and name != "versions.json"

    # A trial only admits the pinned backend at rust-backend/. A stray rust/
    # in the assembled files still counts as an unexpected auxiliary input.
    expected = {
        p: v
        for p, v in tracked(root, version["framework"]["commit"])
        if auxiliary(p) and not p.startswith("rust/")
    }
    for side, paths in version["fixtures"].items():
        commit = version["sources"]["rust-" + side]["commit"]
        for name, pair in tracked(root, commit, *paths):
            expected["integration/sources/" + side + "/" + name] = pair
    for file in TRIAL_PROFILES:
        expected["configs/build/" + file] = expected["tests/build/profiles/" + file]
    require(set(filter(auxiliary, files)) == set(expected), "Unexpected or missing matrix input")
    names = list(expected)
    for start in range(0, len(names), 256):
        part = names[start : start + 256]
        hashes = git(root, "hash-object", "--no-filters", "--", *part).decode().splitlines()
        for name, blob in zip(part, hashes, strict=True):
            require((blob, files[name][1]) == expected[name], "Changed matrix input: " + name)


def describe(root, original=False, pins=None):
    pins, locations = mapping(original, pins)
    framework = revision(root)
    commits = {name: dict(commit=sha, rootTree=oid(root, sha + "^{tree}")) for name, sha in pins.items()}
    sources = {
        name: dict(**commits[branch], branch=branch, path=path, tree=oid(root, pins[branch] + ":" + path))
        for name, (branch, path) in locations.items()
    }
    fixtures = {
        name: {p: oid(root, sources["rust-" + name]["commit"] + ":" + p) for p in paths}
        for name, paths in matrix_fixtures(root, pins, original).items()
    }
    locks = {name: digest(root / name) for name in LOCKS}
    contracts = {name: digest(root / "docs" / name) for name in ("api-v2.json", "events-v2.json")}
    for name in (*("docs/" + p for p in contracts), *(p for p in LOCKS if p.startswith("requirements"))):
        require(
            oid(root, pins["main"] + ":" + name) == oid(root, framework + ":" + name),
            "Main input drift: " + name,
        )
    # Resolve shared policy, key and license from main, without overlaying copies from the fixture.
    for name in ("scripts/audit-dependencies.py", "scripts/github-release.pub", "LICENSE"):
        require(
            oid(root, framework + ":" + name)
            == oid(root, pins["main"] + ":" + name)
            == oid(root, sources["rust-backend"]["commit"] + ":" + name),
            "Shared Rust input drift: " + name,
        )
    tool = digest(root / "devtool")
    require((root / "devtool.sha256").read_text().split() == [tool, "devtool"], "Devtool checksum mismatch")
    return dict(
        freeze="initial" if original else "refresh",
        framework=dict(commit=framework, rootTree=oid(root, framework + "^{tree}")),
        branches=commits,
        sources=sources,
        fixtures=fixtures,
        locks=locks,
        contracts=contracts,
        inventory=dict(commit=pins["main"], tree=oid(root, pins["main"] + ":docs/product-inventory")),
        integrationPlan=oid(
            root, pins["feature/rust-rc-integration"] + ":docs/progress/frontend-fe13-integration.md"
        ),
        devtool=dict(version=DEVTOOL_VERSION, sha256=tool),
        profiles=PROFILES,
    )


def checkout_framework(root, framework):
    """Check out a fresh trial with its profile templates and no native Rust trees."""
    # Retain a complete index, including tracked files absent from the trial.
    # Extract the selected trees below with exclusive creates, never overlays.
    git(root, "update-ref", "--no-deref", "HEAD", framework)
    git(root, "read-tree", framework)
    reserved = ("rust", "rust-frontend", *("configs/build/" + file for file in TRIAL_PROFILES))
    git(root, "restore", "--worktree", "--", ".", *(":(exclude,literal)" + p for p in reserved))
    for file in TRIAL_PROFILES:
        with (
            (root / "tests/build/profiles" / file).open("rb") as src,
            (root / "configs/build" / file).open("xb") as out,
        ):
            shutil.copyfileobj(src, out)


def prepare(destination, original=False, overrides=None):
    pins, locations = mapping(original, overrides)
    root = Path(os.path.abspath(destination))
    require(root == root.resolve() and not root.exists(), "Use a new, unlinked acceptance directory")
    require(
        not root.is_relative_to(ROOT) or root.is_relative_to(ROOT / ".local"),
        "Keep trials outside tracked source",
    )
    require(
        not {
            "GIT_DIR",
            "GIT_WORK_TREE",
            "GIT_INDEX_FILE",
            "GIT_COMMON_DIR",
            "GIT_OBJECT_DIRECTORY",
        }.intersection(os.environ),
        "Unset Git directory overrides before preparing an independent checkout",
    )
    framework = revision(ROOT)
    if not original:
        git(
            ROOT,
            "merge-base",
            "--is-ancestor",
            INITIAL["feature/rust-rc-frontend"],
            pins["feature/rust-rc-frontend"],
        )
    for sha in pins.values():
        require(oid(ROOT, sha + "^{commit}") == sha, "Expected a commit object, not a tag")
    root.mkdir(mode=0o700, parents=True)
    git(root, "init", "-q", "--template=")
    git(
        root,
        "fetch",
        "--quiet",
        "--no-tags",
        "--no-write-fetch-head",
        str(ROOT),
        framework,
        *(f"{sha}:refs/matrix/{branch}" for branch, sha in pins.items()),
    )
    checkout_framework(root, framework)
    # Preserve the exact main subtrees, including its original tests, even if framework tests changed.
    git(root, "restore", "--source=" + pins["main"], "--worktree", "--", "frontend", "backend")
    fixtures = matrix_fixtures(root, pins, original)
    for name in ("frontend", "backend"):
        branch, path = locations["rust-" + name]
        sha = pins[branch]
        extract(root, sha + ":" + path, root / ("rust-" + name))
        extract(root, sha, root / "integration/sources" / name, fixtures[name])
    versions = describe(root, original, overrides)
    versions.update(batch=uuid.uuid4().hex, preparedAt=datetime.now(timezone.utc).isoformat())
    write(root / "versions.json", versions)
    files = inputs(root)
    layout(root, versions, files)
    sources(root, root, framework, list(locations), files)
    local = private(root / ".local/matrix")
    write(
        local / "freeze.json",
        dict(batch=versions["batch"], versions=digest(root / "versions.json"), snapshot=key(files)),
    )
    print("Matrix prepared", versions["batch"], framework)


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--pins", type=Path, help="Reviewed JSON with four exact branch commits")
    selection.add_argument(
        "--initial",
        action="store_true",
        help="Use the original BUILD-01 commits, from before the frontend move.",
    )
    args = parser.parse_args()
    prepare(args.destination, args.initial, read_pins(args.pins))


if __name__ == "__main__":
    main(cli)
