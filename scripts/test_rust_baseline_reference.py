"""F24-154. Offline reference check for the archived Python v0.0.5-rc.1 tree.

Use a non-root, network-none Linux builder with private TMPDIR and a read-only
git archive. Supply --reference DIR --npm-cache DIR (repeat for other caches).
Use --source-only instead of --npm-cache for the schema and signed-offer
checks without building Web assets. The Web report will be null in that mode.
Only an explicitly selected --comparison-toolchain FRONTEND may use the later
Vite/Terser pair. Its output cannot attest a release or a lock-matched build.
All candidates, keys, release feeds and databases here are disposable fixtures.
"""

import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import rust_linux_candidate as linux
from rust_linux_candidate import require
from rust_previous_commit import select_previous_commit

PUBLIC = "91a7096a5f8d24a3277621ad53b84c1f2bfaa533"
# Maintenance handoff section 260. Same database schema and product version,
# different installed executable. The private package used its own predecessor.
MAINTENANCE = "b4df5dc8de3ec5ac5a641c3aba67c01c815e437a"
TAGS = ("refs/tags/v0.0.5", "refs/tags/v0.0.5-rc.2")
VERSION = "0.0.5-rc.1"
# Pin the supplied archive's build inputs before importing any of its code.
# This content checksum does not establish Git ancestry or verify a signed tag.
INPUTS = (
    "backend",
    "frontend",
    "scripts",
    ".github/workflows/linux-release.yml",
    "docs/api-v2.json",
    "examples/central.toml",
    "requirements.lock",
    "requirements-package-probe.txt",
)
INPUT_DIGEST = "1cdc8cd16f70054241ad364803e7bbf6ede2f7fb9373f50b0e0062352f7e2cc4"
COMPARISON = {
    "package.json": "4395dc25c0edd2fbe10cf6a4ef7c23400f8c8225bab0273c14b8376d2c6d7f83",
    "package-lock.json": "4ef7392044e768613e687427022c658b3706a6d12358720e3fc9c1341c38a42d",
}


def check_archive(root):
    require(os.statvfs(root).f_flag & os.ST_RDONLY, "Mount the reference archive read-only")
    entries = {}
    for name in INPUTS:
        source = root / name
        require(not source.is_symlink(), "Unexpected archive link")
        for path in source.rglob("*") if source.is_dir() else [source]:
            require(not path.is_symlink(), "Unexpected archive link")
            if not path.is_dir():
                entries[path.relative_to(root).as_posix()] = linux.digest(path)
    require(linux.web_digest(entries) == INPUT_DIGEST, "Wrong or incomplete reference archive")
    return {
        "archiveInputsSha256": INPUT_DIGEST,
        "referenceLockSha256": entries["frontend/package-lock.json"],
        "webSourceSha256": linux.web_digest(
            {k.removeprefix("frontend/"): v for k, v in entries.items() if k.startswith("frontend/")}
        ),
    }


def reference_schema(archive, work):
    # Match the original package's SCHEMA_VERSION against a real migrated file.
    # Never let the checkout's codex_rc import supply the reference implementation.
    backend = archive / "backend"
    sys.path.insert(0, str(backend))
    from codex_rc import __version__, static_assets
    from codex_rc.server import repository

    for module in (sys.modules["codex_rc"], repository, static_assets):
        require(Path(module.__file__).resolve().is_relative_to(backend), "Wrong reference module")
    web = linux.document(linux.read(archive / "frontend/package.json"))
    api = linux.document(linux.read(archive / "docs/api-v2.json"))
    require(__version__ == VERSION == web["version"] == api["info"]["version"], "Reference version mismatch")
    database = work / "central.sqlite3"
    repo = repository.StateRepository(database)
    with repo.db(write=True) as db:
        repo.upgrade(db, repository.SCHEMA_VERSION, allow_upgrade=True)
    with repo.inspect(database) as db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        require(version == repository.SCHEMA_VERSION == 25, "Reference schema mismatch")
        require(db.execute("PRAGMA quick_check").fetchone()[0] == "ok", "SQLite integrity failure")
        require(db.execute("PRAGMA foreign_key_check").fetchone() is None, "Foreign key failure")
    return {
        "version": __version__,
        "commit": PUBLIC,
        "schemaVersion": version,
    }, static_assets.asset_tree_digest


def run(cwd, *command):
    result = subprocess.run(command, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
    require(result.returncode == 0, f"{Path(command[0]).name} failed with status {result.returncode}")
    return result.stdout


def cache_packages(caches, lock, dest):
    # The builder carries content-addressed npm archives without a registry.
    # Copy only verified, lock-listed packages needed by Linux x64.
    missing = []
    for name, pkg in lock["packages"].items():
        if not name or "linux" not in pkg.get("os", ["linux"]) or "x64" not in pkg.get("cpu", ["x64"]):
            continue
        algorithm, encoded = pkg["integrity"].split("-", 1)
        require(algorithm == "sha512", "Unsupported npm integrity algorithm")
        digest = base64.b64decode(encoded, validate=True).hex()
        relative = Path("_cacache/content-v2/sha512", digest[:2], digest[2:4], digest[4:])
        source = next((base / relative for base in caches if (base / relative).is_file()), None)
        if source is None:
            missing.append(name.removeprefix("node_modules/") + "@" + pkg["version"])
            continue
        body = linux.read(source, 64 << 20)
        require(hashlib.sha512(body).hexdigest() == digest, "Wrong npm archive checksum")
        target = dest / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(body)
    require(not missing, "Offline cache lacks " + ", ".join(sorted(missing)))


def build_web(archive, work, caches, comparison):
    require(run(work, "node", "--version").strip() == b"v22.23.5", "Unexpected Node.js version")
    frontend = work / "frontend"
    # The source, application version, Vite configuration and build command
    # always come from rc.1. Resolve dependencies in a separate directory.
    shutil.copytree(archive / "frontend", frontend, copy_function=shutil.copyfile)
    frontend.chmod(0o700)
    tools = work / "dependencies"
    tools.mkdir()
    for name, pinned in COMPARISON.items():
        data = linux.read((comparison or frontend) / name)
        if comparison:
            require(linux.sha(data) == pinned, "Unexpected comparison toolchain")
        (tools / name).write_bytes(data)
    lock = linux.document(linux.read(tools / "package-lock.json"))
    cache_packages(caches, lock, Path(os.environ["npm_config_cache"]))
    run(tools, "npm", "ci", "--offline", "--no-audit", "--no-fund", "--ignore-scripts")
    (tools / "node_modules").rename(frontend / "node_modules")
    versions = {}
    for package in ("vite", "terser"):
        actual = linux.document(linux.read(frontend / "node_modules" / package / "package.json"))
        require(actual["version"] == lock["packages"]["node_modules/" + package]["version"], "Tool mismatch")
        versions[package] = actual["version"]
    with patch.dict(os.environ, VITE_CODEX_RC_BUILD=PUBLIC):
        run(frontend, "npm", "run", "build")
    return frontend / "dist", {
        "referenceLockMatched": comparison is None,
        "lockSha256": linux.digest(tools / "package-lock.json"),
        **versions,
    }


def web_reference(archive, work, dist, tree_digest):
    files = linux.workbench(dist)
    require("portable-release.json" not in files, "Expected an unstaged predecessor")
    digest = tree_digest(dist)
    require(digest == linux.web_digest({k: linux.sha(v) for k, v in files.items()}), "Web digest mismatch")
    # Exercise the archived retention script with a synthetic next build.
    # Use the existing Rust candidate checks for its manifest and copied files.
    candidate = work / "next" / "dist"
    (candidate / "assets").mkdir(parents=True)
    (candidate / "sw.js").write_bytes(b"// synthetic candidate\n")
    (candidate / "assets/synthetic-01234567.js").write_bytes(b"void 0;\n")
    (candidate / "index.html").write_bytes(
        b'<head><script src="/assets/synthetic-01234567.js"></script></head>'
    )
    commit = linux.sha(b"synthetic next workbench")[:40]
    run(
        work,
        "node",
        archive / "frontend/scripts/prepare-portable-release.mjs",
        dist,
        candidate,
        PUBLIC,
        commit,
    )
    staged = linux.workbench(candidate)
    origins, manifest = linux.retained(staged, commit)
    expected = {name for name in files if linux.FINGERPRINT.fullmatch(name)}
    require(expected and set(origins) == expected, "Incomplete predecessor assets")
    for name in expected:
        for suffix in ("", ".br", ".gz"):
            require(staged.get(name + suffix) == files.get(name + suffix), "Changed predecessor asset")
    require(manifest["previousCommit"] == PUBLIC, "Wrong predecessor commit")
    require(manifest["previousIndexSha256"] == linux.sha(files["index.html"]), "Wrong predecessor digest")
    require(tree_digest(dist) == digest, "Predecessor tree changed")
    return {
        "frontendFiles": len(files),
        "frontendSha256": digest,
        "previousIndexSha256": manifest["previousIndexSha256"],
        "retainedAssets": len(expected),
    }


def fixture_release(binary, folder, key, version, commit, previous, schema):
    """Use the original signer with a JSON test payload. No binary is executed."""
    folder.mkdir()
    info = dict(version=version, commit=commit, previousCommit=previous, schemaVersion=schema)
    payload = json.dumps(dict(info, sqliteVersion="fixture")).encode()
    evidence = {
        "commit": commit,
        "resources": info,
        "sqliteVersion": "fixture",
        "trackedSourceModified": False,
        "buildPlatform": {"machine": "x86_64", "system": "Linux"},
        "packageBytes": len(payload),
        "packageSha256": linux.sha(payload),
    }
    contents = {"codex-rc": payload, "evidence.json": json.dumps(evidence).encode()}
    with tarfile.open(folder / binary["ARCHIVE"], "x:gz") as package:
        for name in sorted(binary["FILES"]):
            body = contents.get(name, b"synthetic")
            entry = tarfile.TarInfo(name)
            entry.size = len(body)
            package.addfile(entry, io.BytesIO(body))
    binary["sign"](folder, key, version)
    return folder


def github_offer(worker, source, version, channel, current, key, work):
    # Substitute only the feed and transport. Actual discovery, version ordering,
    # signature verification, and commit/schema checks all run in the archive.
    def feed(*args):
        return [(version, "-rc" in version, True)], []

    def download(tag, name, destination):
        require(tag == version and name in worker["ASSETS"], "Unexpected download")
        shutil.copyfile(source / name, destination / name)

    discover = worker["discover"]
    with patch.dict(discover.__globals__, releases=feed, download=download):
        return discover({}, channel, current, key, work)


def check_relation(worker, folder, key, version, current, *, local, accepted):
    channel = "preview" if "-rc" in version else "stable"
    with tempfile.TemporaryDirectory() as tmp:
        if local:
            try:
                result = worker["discover_local"](folder, channel, current, key, Path(tmp))
            except RuntimeError as exc:
                require(not accepted and str(exc) == "Incompatible local release", "Wrong local rejection")
            else:
                require(accepted and result["installable"], "Unexpected local package decision")
        else:
            result = github_offer(worker, folder, version, channel, current, key, Path(tmp))
            require(result["installable"] is accepted, "Unexpected public package decision")
    # Independently exercise the install-time predecessor check on the same
    # signed fixture. The inspector reads the JSON payload, never a program.
    binary = worker["B"]
    with tempfile.TemporaryDirectory() as tmp:
        try:
            verified, commit = binary["prepare"](
                folder,
                Path(tmp),
                key,
                current,
                lambda path: linux.document(linux.read(path)),
                expected=version,
            )
        except ValueError as exc:
            require(
                not accepted and str(exc) == "Incompatible previous build or database",
                "Unexpected install-time rejection",
            )
        else:
            require(
                accepted and linux.document(linux.read(verified))["commit"] == commit,
                "Wrong verified payload",
            )


def compatibility(archive, work, reference):
    worker = runpy.run_path(str(archive / "scripts/github-update.py"))
    secret, public = work / "test.key", work / "test.pub"
    run(work, "/usr/bin/openssl", "genpkey", "-algorithm", "ED25519", "-out", secret)
    run(work, "/usr/bin/openssl", "pkey", "-in", secret, "-pubout", "-out", public)
    private = dict(reference, commit=MAINTENANCE)
    older = dict(reference, schemaVersion=24)
    public_tags = {}
    for ref in TAGS:
        version = ref.removeprefix("refs/tags/v")
        commit = linux.sha(("synthetic candidate " + version).encode())[:40]
        selected = select_previous_commit(ref, commit, MAINTENANCE)
        require(selected == reference["commit"], "Selector differs from the archived public baseline")
        folder = fixture_release(
            worker["B"], work / version, secret, version, commit, selected, reference["schemaVersion"]
        )
        check_relation(worker, folder, public, version, reference, local=False, accepted=True)
        check_relation(worker, folder, public, version, private, local=False, accepted=False)
        check_relation(worker, folder, public, version, older, local=False, accepted=False)
        public_tags[ref] = selected
        if version == "0.0.5":
            # Identical target and schema isolate the previous-commit decision.
            local = fixture_release(
                worker["B"],
                work / "maintenance",
                secret,
                version,
                commit,
                MAINTENANCE,
                reference["schemaVersion"],
            )
            check_relation(worker, local, public, version, private, local=True, accepted=True)
            check_relation(worker, local, public, version, reference, local=True, accepted=False)
            check_relation(worker, folder, public, version, private, local=True, accepted=False)
            check_relation(worker, local, public, version, reference, local=False, accepted=False)
            # Changing the declared predecessor alone cannot convert a signed
            # maintenance package to a public one. Only mutate the disposable fixture.
            binary = worker["B"]
            manifest = local / binary["MANIFEST"]
            original = linux.read(manifest)
            require(original.count(MAINTENANCE.encode()) == 1, "Missing signed predecessor")
            manifest.write_bytes(original.replace(MAINTENANCE.encode(), PUBLIC.encode()))
            try:
                binary["verify_manifest"](local, public)
            except subprocess.CalledProcessError as exc:
                require(exc.returncode == 1, "Unexpected signature check failure")
            else:
                raise linux.Rejected("Changed predecessor accepted")
    return {"public": public_tags, "maintenance": MAINTENANCE, "crossedPairsRejected": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--reference", type=Path, required=True, help="Read-only rc.1 archive root")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--npm-cache", type=Path, action="append", help="Offline npm cache root")
    mode.add_argument("--source-only", action="store_true", help="Skip the Web build and report no assets")
    parser.add_argument("--comparison-toolchain", type=Path, help="Explicitly use the audited 0.0.5 Web lock")
    args = parser.parse_args()
    if args.source_only and args.comparison_toolchain:
        parser.error("--comparison-toolchain requires --npm-cache")
    os.umask(0o077)
    parent = linux.offline()
    archive = linux.directory(args.reference)
    inputs = check_archive(archive)
    caches = [linux.directory(path) for path in args.npm_cache or ()]
    comparison = linux.directory(args.comparison_toolchain) if args.comparison_toolchain else None
    with tempfile.TemporaryDirectory(dir=parent, prefix="baseline-") as scratch:
        work = Path(scratch)
        env = {
            "PATH": os.environ["PATH"],
            "LANG": "C.UTF-8",
            "TZ": "UTC",
            "npm_config_offline": "true",
            "npm_config_update_notifier": "false",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        for name in ("HOME", "TMPDIR", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "npm_config_cache"):
            path = work / name
            path.mkdir(mode=0o700)
            env[name] = str(path)
        env.update(TMP=env["TMPDIR"], TEMP=env["TMPDIR"], SQLITE_TMPDIR=env["TMPDIR"])
        with patch.dict(os.environ, env, clear=True), patch.object(tempfile, "tempdir", env["TMPDIR"]):
            reference, tree_digest = reference_schema(archive, work)
            offers = compatibility(archive, work, reference)
            assets = None
            if not args.source_only:
                dist, toolchain = build_web(archive, work, caches, comparison)
                assets = web_reference(archive, work, dist, tree_digest) | toolchain
            check_archive(archive)
    print(
        json.dumps(
            {
                "reference": reference,
                **inputs,
                "syntheticSignedOffers": offers,
                "unstagedWeb": assets,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    try:
        main()
    except linux.Rejected as exc:
        raise SystemExit(str(exc)) from None
