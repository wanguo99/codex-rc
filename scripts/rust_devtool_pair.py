"""Verify two in-tree Devtool test-integration builds before a private A/C rehearsal.

Read-only. The target folders may be preserved copies. The evidence must still
come from the same clean source snapshot, including the individual test runs.
This check does not grant release approval or replace trusted dependency audits.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.build.artifacts import verify_web
from scripts.build.common import digest, key, read as read_json, require
from scripts.rust_baseline import INITIAL_TOOL, TOOL, git, tool_for
from scripts.rust_build_source import validate_predecessor
from scripts.rust_devtool_offline import PROFILES

DEVTOOL_VERSIONS = {INITIAL_TOOL: "0.35.13", TOOL: "0.35.14"}


def read(path):
    require(path.resolve(strict=True) == path, "Indirect evidence: " + path.name)
    record = read_json(path)
    require(isinstance(record, dict), "Expected an object: " + path.name)
    return record


def archive_entries(commit):
    """Rebuild Devtool's file digest from a trusted commit, without exporting to disk."""
    entries = {}
    cmd = ["git", "--no-replace-objects", "archive", "--format=tar", commit]
    with subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE) as process:
        with tarfile.open(fileobj=process.stdout, mode="r|") as archive:
            for entry in archive:
                if entry.isdir():
                    continue
                require(entry.isfile() and entry.name not in entries, "Unexpected source member")
                with archive.extractfile(entry) as stream:
                    sha = hashlib.file_digest(stream, "sha256").hexdigest()
                entries[entry.name] = [sha, bool(entry.mode & 0o100)]
        # Drain Git's final block padding before waiting on a small pipe.
        process.stdout.read()
        require(process.wait() == 0, "Failed to read source")
    return entries


def snapshot(commit):
    require(re.fullmatch("[0-9a-f]{40}", commit), "Expected a full revision")
    tool = tool_for(commit)
    git("merge-base", "--is-ancestor", commit, "HEAD")
    entries = archive_entries(commit)
    require(entries.get("devtool") == [tool, True], "Unexpected Devtool binary")
    checksum = hashlib.sha256(f"{tool}  devtool\n".encode("ascii")).hexdigest()
    require(entries.get("devtool.sha256") == [checksum, False], "Unexpected Devtool checksum file")
    require("versions.json" not in entries, "Use the separate pinned matrix verifier")
    return entries


def source(entries, folder, commit):
    files = {
        name[len(folder) + 1 :]: value for name, value in entries.items() if name.startswith(folder + "/")
    }
    require(files, "Missing source directory")
    return dict(path=folder, commit=commit, digest=key(files))


def builders(profile, entries, base, server):
    """Recompute the two Devtool image input keys from the archived checkout."""
    for image in (base, server):
        require(isinstance(image, str) and re.fullmatch("sha256:[0-9a-f]{64}", image), "Invalid builder ID")
    files = ("packaging/builder/Dockerfile", "scripts/build-portable-sqlite.py", "scripts/build-image.sh")
    inputs = key({name: entries[name][0] for name in files})
    if profile == PROFILES["A"]:
        require(server == base, "The original service must use the base image")
        service = entries["requirements.lock"][0]
    else:
        require(profile == PROFILES["C"], "Unexpected service profile")
        service = key(
            base,
            entries["packaging/builder/rust.Dockerfile"][0],
            entries["scripts/build/rust_image.py"][0],
            entries["rust/Cargo.toml"][0],
            entries["rust/Cargo.lock"][0],
        )
    return {
        "builder": dict(image=base, inputs=inputs),
        "builder-backend": dict(image=server, inputs=service),
    }


def receipts(reports, identity, frontend, backend, entries, target):
    root = reports / identity["run"] / identity["profile"]
    require(root == root.resolve(strict=True), "Indirect receipts")
    inputs = read(root / "inputs.json")
    require(
        inputs.get("dirty") is False and all(inputs.get(k) == v for k, v in identity.items()),
        "Different input snapshot",
    )
    tool = entries["devtool"][0]
    require(
        inputs.get("devtool") == {"sha256": tool, "version": DEVTOOL_VERSIONS[tool]},
        "Unexpected Devtool receipt",
    )
    base = frontend["image"]
    expected_tasks = builders(identity["profile"], entries, base, backend["image"])
    test = dict(image=base, frontendSha256=backend["frontendSha256"])
    expected_tasks.update({"frontend": frontend, "backend": backend, "test-integration": test})
    for task, evidence in expected_tasks.items():
        row = read(root / (task + ".json"))
        expected = {**identity, **evidence, "task": task, "status": "verified"}
        require(
            row.get("dirty") is False and all(row.get(k) == v for k, v in expected.items()),
            "Missing or mismatched receipt: " + task,
        )
    report = read(target / "reports/integration/report.json")
    require(
        report.get("dirty") is False
        and report == dict(identity, **test, suite="integration", status="verified"),
        "Mismatched integration report",
    )
    tested = read(root / "test-integration/integration.json")
    require(tested.get("dirty") is False and tested == backend, "Service differs from tested binary")
    return inputs


def python_probe(probe, commit, sha, count):
    require(
        probe["packageSha256"] == sha
        and probe["commit"] == commit
        and probe["entry"] == "service"
        and probe.get("help") is True
        and probe.get("maintenanceExitStatus") is True
        and type(probe["verifiedWebFiles"]) is int
        and probe["verifiedWebFiles"] == count
        and probe["trackedSourceModified"] is False,
        "Wrong Python service probe",
    )


def verify(label, folder, reports, commit, entries):
    require(folder.resolve(strict=True) == folder, "Use an absolute, unlinked Devtool target")
    web, server = folder / "frontend", folder / "backend"
    assets = verify_web(web)
    fe = read(web / "build-evidence.json")
    be = read(server / "build-evidence.json")
    run = be["run"]
    require(re.fullmatch("[0-9]{8}T[0-9]{6}Z-[a-f0-9]{32}", run), "Unexpected run identifier")
    identity = dict(profile=PROFILES[label], commit=commit, dirty=False, run=run, snapshot=key(entries))
    for job in (fe, be):
        require(
            job.get("dirty") is False and all(job.get(k) == v for k, v in identity.items()),
            "Mixed or dirty builds",
        )
        require(job["frontendSha256"] == assets["sha256"], "Different embedded Web")
    require(fe["frontendFiles"] == len(assets["files"]), "Wrong Web file count")
    inputs = receipts(reports, identity, fe, be, entries, folder)
    backend, directory = ("backend", "backend") if label == "A" else ("rust-backend", "rust")
    web_source = source(entries, "frontend", commit)
    server_source = source(entries, directory, commit)
    require(
        inputs["sources"] == {"frontend": web_source, backend: server_source}
        and inputs["backendDirectory"] == directory
        and fe["frontend"] == be["frontend"] == web_source
        and be["backend"] == server_source,
        "Unexpected Web or service origin",
    )
    require(
        inputs["contracts"]
        == {name: entries["docs/" + name][0] for name in ("api-v2.json", "events-v2.json")},
        "Unexpected contract revision",
    )
    locks = [
        "requirements.lock",
        "requirements-dev.txt",
        "requirements-test.txt",
        "requirements-package-probe.txt",
        "frontend/package.json",
        "frontend/package-lock.json",
    ]
    if label == "C":
        locks.extend(["rust-backend/Cargo.toml", "rust-backend/Cargo.lock"])
    require(
        inputs["locks"] == {p: entries[p.replace("rust-backend/", "rust/")][0] for p in locks},
        "Wrong dependency locks",
    )
    binary = server / "codex-rc"
    require(
        binary.is_file() and binary.resolve() == binary and binary.stat().st_mode & 0o100, "Missing service"
    )
    sha = digest(binary)
    require(sha == be["binarySha256"] and be["binaryBytes"] == binary.stat().st_size, "Service changed")
    if label == "C":
        metadata = server / "package-info.json"
        info = read(metadata)
        validate_predecessor(info, be)
        require(
            info["buildProfile"] == "build"
            and info["frontendFiles"] == len(assets["files"])
            and digest(metadata) == be["packageInfoSha256"]
            and be["locks"] == inputs["locks"],
            "Wrong Rust metadata",
        )
        inventory = read(server / "component-inventory.json")
        review = read(server / "notice-review.json")
        require(
            inventory["packageSha256"] == review["packageSha256"] == sha
            and inventory["commit"]
            == inventory["webCommit"]
            == review["commit"]
            == review["webCommit"]
            == commit
            and inventory["embedded"] == assets["files"]
            and inventory["requiresManualReview"] is review["requiresManualReview"] is True,
            "Wrong Rust inventory",
        )
    else:
        python_probe(read(server / "evidence.json"), commit, sha, len(assets["files"]))
    return dict(run=run, sha256=sha, web=assets["sha256"], files=len(assets["files"]), base=fe["image"])


def pair(commit, origin, rust, reports):
    entries = snapshot(commit)
    a = verify("A", origin, reports, commit, entries)
    c = verify("C", rust, reports, commit, entries)
    # Compare the shared Web/integration environment, not the Rust build layer.
    base_a, base_c = a.pop("base"), c.pop("base")
    require(base_a == base_c, "Different base images for paired tests")
    require(
        a["web"] == c["web"] and a["sha256"] != c["sha256"] and a["run"] != c["run"],
        "Expected distinct services with the same Web",
    )
    return dict(commit=commit, snapshot=key(entries), A=a, C=c)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("commit")
    cli.add_argument("--origin", type=Path, default=ROOT / "output" / PROFILES["A"] / "target")
    cli.add_argument("--rust", type=Path, default=ROOT / "output" / PROFILES["C"] / "target")
    cli.add_argument("--reports", type=Path, default=ROOT / ".local/acceptance")
    args = cli.parse_args()
    try:
        print(json.dumps(pair(**vars(args)), sort_keys=True))
    except (KeyError, ValueError, TypeError, OSError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        cli.exit(1, f"Rejected Devtool pair: {exc}\n")


if __name__ == "__main__":
    main()
