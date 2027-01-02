"""F24-154. Export the previous Web source from the current standalone Linux checkout.

Supply the trusted HEAD, the selector's result and the same explicit selection
inputs. A workflow ref selects a policy only. It is never resolved as a revision.
Use --branch for a short branch name or --ref '' for a local build. Pass the
same --event and --baseline to both the selector and this exporter.
No Rust executable, update authorization, release tag or npm command is involved.
"""

import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rust_publish_source as repo
from rust_candidate_assets import NPM_PATH
from rust_linux_candidate import SHA256, Rejected, digest, document, require, sha, web_digest
from rust_previous_commit import BASELINES, EVENTS, RC1, SHA, Once, select_previous_commit

REPORT = "baseline-source.json"
MAX_FILES = 20_000
MAX_BYTES = 128 << 20


def selection(commit, previous_commit, ref, branch, baseline, *, event=None):
    require((branch is None) != (ref is None), "Specify one branch or workflow ref")
    if branch is not None:
        require(
            isinstance(branch, str) and branch and not branch.startswith(("-", "refs/")),
            "Expected a short branch name",
        )
        ref = "refs/heads/" + branch
    require(isinstance(ref, str) and (ref == "" or ref.startswith("refs/")), "Expected a full workflow ref")
    selected = select_previous_commit(ref, commit, baseline, event=event)
    require(previous_commit == selected, "Previous Web commit differs from the selector")
    policy = "pin" if ref in BASELINES else "variable" if baseline else "default"
    return ref, policy


def check_checkout(source, commit):
    objects = source / ".git/objects"
    store = repo.directory(objects, private=False)
    # The shared checkout check excludes alternates, grafts and linked worktrees.
    # A pack or loose-object directory must not redirect reads either.
    pending = [objects]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    pending.append(entry.path)
                else:
                    require(entry.is_file(follow_symlinks=False), "Unexpected Git object store link")
    identity = repo.checkout(source)
    require(
        repo.git(source, "rev-parse", "--path-format=absolute", "--git-path", "objects")
        == os.fsencode(objects)
        and repo.git(source, "rev-parse", "--verify", "HEAD^{commit}") == commit.encode(),
        "Unexpected object store or candidate HEAD",
    )
    return identity, store


def member_path(name):
    parts = name.split("/")
    require(
        parts[0] == "frontend"
        and not {"", ".", "..", ".git"}.intersection(parts)
        and not re.search(r"[\\\x00-\x1f\x7f]", name),
        "Unexpected frontend member path",
    )
    return Path(*parts)


def tree_files(source, previous):
    # git archive represents a gitlink as a directory. Check the actual modes
    # and object IDs first, even when a caller supplied the raw archive digest.
    raw = repo.git(source, "ls-tree", "-rlz", "--full-tree", previous, "--", "frontend", raw=True)
    require(raw.endswith(b"\0") and raw.count(b"\0") <= MAX_FILES, "Invalid frontend tree")
    tree = {}
    size = 0
    for row in raw[:-1].split(b"\0"):
        metadata, name = row.split(b"\t", 1)
        mode, kind, oid, length = metadata.decode("ascii").split()
        path = member_path(name.decode("utf-8"))
        require(
            len(path.parts) > 1
            and path not in tree
            and kind == "blob"
            and mode in ("100644", "100755")
            and SHA.fullmatch(oid)
            and length.isdigit(),
            "Expected unique regular Git blobs",
        )
        size += int(length)
        require(size <= MAX_BYTES, "Oversized frontend tree")
        tree[path] = (mode, oid, int(length))
    require(
        {Path("frontend/package.json"), Path("frontend/package-lock.json")} <= tree.keys(),
        "Missing frontend dependency inputs",
    )
    return tree


def write_new(path, data, mode=0o600):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, "wb") as stream:
        require(stream.write(data) == len(data), "Incomplete source write")


def check_staged(stage, hashes, record):
    # Read back the exact files about to be handed to the offline Web builder.
    expected = {Path("frontend") / name: value for name, value in hashes.items()}
    expected[Path(REPORT)] = sha(record)
    directories = {parent for path in expected for parent in path.parents if parent.parts}
    repo.directory(stage)
    for path in stage.rglob("*"):
        relative = path.relative_to(stage)
        info = path.lstat()
        require(info.st_uid == os.geteuid() and not info.st_mode & 0o077, "Non-private staged entry")
        if relative in directories:
            require(stat.S_ISDIR(info.st_mode), "Replaced staged directory")
            continue
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and relative in expected
            and digest(path) == expected.pop(relative),
            "Unexpected or changed staged file",
        )
    require(not expected, "Missing staged files")


def unpack(raw, previous, tree, stage):
    directories = {parent for path in tree for parent in path.parents if parent.parts}
    require(directories.isdisjoint(tree), "Conflicting source paths")
    hashes = {}
    seen = set()
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        require(archive.pax_headers.get("comment") == previous, "Wrong archive commit")
        for item in archive:
            path = member_path(item.name)
            require(
                path not in seen
                and not item.linkname
                and item.sparse is None
                and item.pax_headers.get("comment") == previous,
                "Duplicate or invalid archive member",
            )
            seen.add(path)
            if path in directories:
                require(item.type == tarfile.DIRTYPE and item.size == 0, "Expected source directory")
                (stage / path).mkdir(mode=0o700)
                continue
            require(path in tree and item.type == tarfile.REGTYPE, "Unexpected archive entry")
            mode, oid, length = tree[path]
            require(item.size == length, "Wrong archive file length")
            with archive.extractfile(item) as stream:
                data = stream.read()
            # Match Git's object identity as well as the independent SHA-256 handoff.
            blob = hashlib.sha1(f"blob {length}\0".encode(), usedforsecurity=False)
            blob.update(data)
            require(blob.hexdigest() == oid, "Archive bytes differ from Git")
            write_new(stage / path, data, 0o700 if mode == "100755" else 0o600)
            hashes[path.relative_to("frontend").as_posix()] = sha(data)
        tail = raw[archive.offset :]
        require(
            seen == directories | tree.keys() and len(tail) >= 1024 and len(raw) % 512 == 0 and not any(tail),
            "Incomplete archive or trailing data",
        )
    return hashes


def check_packages(frontend, previous):
    package = document((frontend / "package.json").read_bytes())
    lock = document((frontend / "package-lock.json").read_bytes())
    packages = lock.get("packages")
    require(
        lock.get("lockfileVersion") == 3
        and isinstance(packages, dict)
        and isinstance(packages.get(""), dict),
        "Expected an npm v3 lock with root package",
    )
    root = packages[""]
    for key in ("name", "version"):
        value = package.get(key)
        require(
            isinstance(value, str) and value.strip() and value == root.get(key) == lock.get(key),
            "Mismatched package identity",
        )
    require(previous != RC1 or package["version"] == "0.0.5-rc.1", "Unexpected public rc.1 Web version")
    require(package.get("license") == root.get("license"), "Mismatched package license")
    for field in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        deps = package.get(field, {})
        require(isinstance(deps, dict) and deps == root.get(field, {}), "Mismatched dependency declarations")
        for name, spec in deps.items():
            entry = packages.get("node_modules/" + name)
            require(
                isinstance(spec, str) and spec and isinstance(entry, dict) and entry.get("version") == spec,
                "Expected a locked direct dependency",
            )
    for path, entry in packages.items():
        if not path:
            continue
        match = NPM_PATH.fullmatch(path)
        require(
            match and not {".", ".."}.intersection(path.split("/")) and isinstance(entry, dict),
            "Invalid locked dependency path",
        )
        name = match[2]
        version = entry.get("version")
        integrity = entry.get("integrity")
        url = f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz"
        require(
            not entry.get("link")
            and isinstance(version, str)
            and re.fullmatch(r"[0-9A-Za-z.+-]+", version)
            and entry.get("resolved") == url
            and isinstance(integrity, str)
            and integrity.startswith("sha512-")
            and len(base64.b64decode(integrity[7:], validate=True)) == 64,
            "Invalid locked dependency source",
        )
    return package["version"]


def destination(output, source):
    scratch = Path(os.environ["TMPDIR"])
    repo.directory(scratch)
    parent = repo.directory(output.parent)
    require(
        output.parent.is_relative_to(scratch)
        and output.name not in ("", ".", "..")
        and not output.is_relative_to(source / ".git")
        and not output.is_relative_to(source / "frontend"),
        "Expected a private output under TMPDIR",
    )
    if repo.absent(output):
        return parent, None
    identity = repo.directory(output)
    require(not any(output.iterdir()), "Expected empty output")
    return parent, identity


def export_frontend(
    *, commit, previous_commit, output, ref=None, branch=None, baseline=None, archive_sha256=None, event=None
):
    ref, policy = selection(commit, previous_commit, ref, branch, baseline, event=event)
    require(archive_sha256 is None or SHA256.fullmatch(archive_sha256), "Invalid expected archive SHA-256")
    source = Path.cwd()
    target = destination(output, source)
    identity = check_checkout(source, commit)
    if ref:
        repo.git(source, "check-ref-format", ref)
    repo.ancestor(source, previous_commit, commit)
    tree = tree_files(source, previous_commit)
    raw = repo.git(source, "archive", previous_commit, "frontend", raw=True)
    require(len(raw) <= 2 * MAX_BYTES, "Oversized frontend archive")
    archive_digest = sha(raw)
    require(archive_sha256 is None or archive_digest == archive_sha256, "Frontend archive digest mismatch")
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".web-baseline-") as private:
        stage = Path(private) / "complete"
        stage.mkdir(mode=0o700)
        hashes = unpack(raw, previous_commit, tree, stage)
        report = dict(
            format="codex-rc-web-baseline-v1",
            ref=ref,
            selection=policy,
            currentCommit=commit,
            previousWebCommit=previous_commit,
            archiveSha256=archive_digest,
            archivePinned=archive_sha256 is not None,
            webSourceSha256=web_digest(hashes),
            files=len(hashes),
            packageSha256=hashes["package.json"],
            lockSha256=hashes["package-lock.json"],
            webVersion=check_packages(stage / "frontend", previous_commit),
        )
        if event is not None:
            report["event"] = event
        record = (json.dumps(report, sort_keys=True) + "\n").encode()
        write_new(stage / REPORT, record)
        require(check_checkout(source, commit) == identity, "Checkout changed during export")
        check_staged(stage, hashes, record)
        require(destination(output, source) == target, "Output changed during export")
        # A single same-filesystem rename publishes both files and evidence.
        # Linux refuses to replace a non-empty directory or a non-directory.
        stage.rename(output)
    return report


def check_handoff(stage, receipt, commit, previous, built):
    """Rebind the built public tree to the separately measured Git export."""
    require(SHA256.fullmatch(receipt), "Invalid Web source receipt")
    path = stage / REPORT
    raw = path.read_bytes()
    require(not path.is_symlink() and sha(raw) == receipt, "Web source receipt changed")
    record = document(raw)
    fallback = previous if record["selection"] == "variable" else None
    _, policy = selection(commit, previous, record["ref"], None, fallback, event=record.get("event"))
    require(
        record["selection"] == policy
        and record["format"] == "codex-rc-web-baseline-v1"
        and record["currentCommit"] == commit
        and record["previousWebCommit"] == previous
        and SHA256.fullmatch(record["archiveSha256"])
        and type(record["archivePinned"]) is bool
        and type(record["files"]) is int,
        "Wrong Web predecessor identity",
    )
    frontend = stage / "frontend"
    repo.directory(frontend)
    tree = {}
    for root, dirs, files in os.walk(frontend, onerror=raise_error):
        folder = Path(root)
        for name in dirs.copy():
            entry = folder / name
            require(not entry.is_symlink(), "Unexpected source link")
            if folder == frontend and name in ("dist", "node_modules"):
                dirs.remove(name)
        for name in files:
            entry = folder / name
            require(entry.is_file() and not entry.is_symlink(), "Unexpected Web source input")
            tree[entry.relative_to(frontend).as_posix()] = digest(entry)
    require(
        record["files"] == len(tree)
        and record["webSourceSha256"] == web_digest(tree)
        and record["packageSha256"] == tree["package.json"]
        and record["lockSha256"] == tree["package-lock.json"]
        and record["webVersion"] == check_packages(frontend, previous),
        "Web source changed after export",
    )
    require("portable-release.json" not in built and "index.html" in built, "Expected clean previous Web")
    assets = web_digest({name: sha(data) for name, data in built.items()})
    if previous == RC1:
        require(
            record["archivePinned"]
            and record["archiveSha256"] == "5e712c90e397bd0a00dac3aec88c0390a35d6cdf641d07b2c78e8d69e2c027df"
            and record["webSourceSha256"]
            == "ffdba620d342e013182b9dfa9a02b45369ac4cfd0abc3853c3a4720895d78e92"
            and assets == "2d382e6e641937feb67503248862616576234c709f9d0dab502754798ef1a685",
            "Public rc.1 source or locked Web output differs",
        )
    return {**record, "frontendSha256": assets, "indexSha256": sha(built["index.html"])}


def raise_error(error):
    raise error


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.register("action", None, Once)
    parser.add_argument("--event", choices=EVENTS, help="Use the same explicit event as the selector")
    route = parser.add_mutually_exclusive_group(required=True)
    route.add_argument("--ref", help="Full workflow ref or an empty local ref")
    route.add_argument("--branch", help="Short branch name, even if it resembles a tag")
    parser.add_argument("--baseline", help="Selector fallback for unpinned refs only")
    parser.add_argument("--commit", required=True)
    parser.add_argument("--previous-commit", required=True, help="Expected previous Web source SHA")
    parser.add_argument("--archive-sha256", help="Expected raw git archive SHA-256")
    parser.add_argument(
        "--output", required=True, type=Path, help="New or empty private directory under TMPDIR"
    )
    try:
        result = export_frontend(**vars(parser.parse_args(argv)))
    except Rejected as exc:
        parser.exit(1, f"Web baseline rejected. {exc}\n")
    except (
        ValueError,
        KeyError,
        OSError,
        RecursionError,
        tarfile.TarError,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(1, f"Web baseline rejected ({type(exc).__name__})\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
