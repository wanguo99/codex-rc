"""Bind a private Linux Rust build to its committed Web and service inputs."""

import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys


def check(value, message):
    if not value:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def load(path, *, expected=None):
    check(stat.S_ISREG(path.lstat().st_mode) and path.stat().st_size <= 65536, "Invalid build metadata")
    raw = path.read_bytes()
    if expected is not None:
        check(sha256(raw).hexdigest() == expected, "Build metadata digest mismatch")
    value = json.loads(raw)
    check(isinstance(value, dict), "Invalid build metadata")
    return value


MATRIX_FILES = ("build-evidence.json", "package-info.json")


def matrix_option(parser):
    parser.add_argument(
        "--matrix-source",
        nargs=3,
        metavar=("RUST_COMMIT", "WEB_COMMIT", "EVIDENCE_SHA256"),
        help="Test a pinned C/D build. Supply both expected commits and the independently verified "
        "SHA-256 of the adjacent backend/build-evidence.json.",
    )


def matrix_package(binary, dist, pins):
    """Bind the two matrix fixtures to the verified C/D run, never a release or predecessor."""
    from build.artifacts import manifest
    from build.rust_archive import check_package

    rust, web, expected = pins
    check(re.fullmatch("[0-9a-f]{64}", expected), "Missing matrix evidence digest")
    evidence = load(binary.with_name("build-evidence.json"), expected=expected)
    report = evidence["packageInfoSha256"]
    check(re.fullmatch("[0-9a-f]{64}", report), "Missing package digest")
    info = load(binary.with_name("package-info.json"), expected=report)
    assets = manifest(dist.resolve(strict=True))
    check_package(info, rust, web, assets["sha256"], len(assets["files"]))
    # The integration checkout assembles pinned trees over the framework commit.
    # Its dirty flag is expected only here, after verifying a separately pinned receipt.
    sources = evidence["sources"]
    frontend = "rust-frontend" if "rust-frontend" in sources else "frontend"
    profile = "config-rust-backend-" + ("rust-frontend" if frontend == "rust-frontend" else "origin-frontend")
    check(
        evidence["profile"] == profile
        and evidence["buildProfile"] == info["buildProfile"] == "build"
        and evidence["dirty"] is True
        and evidence.get("trackedSourceModified", False) is False
        and evidence.get("release", False) is False
        and evidence["sourceCommit"] == rust
        and evidence["webCommit"] == web
        and sources == {"rust-backend": evidence["backend"], frontend: evidence["frontend"]}
        and evidence["frontendSha256"] == assets["sha256"]
        and evidence["binaryBytes"] == binary.stat().st_size
        and evidence["binarySha256"] == digest(binary),
        "Mismatched matrix evidence",
    )
    for name, path, commit in (("rust-backend", "rust", rust), (frontend, frontend, web)):
        source = sources[name]
        check(
            source["path"] == path
            and source["commit"] == commit
            and re.fullmatch("[0-9a-f]{40}", source["tree"])
            and re.fullmatch("[0-9a-f]{64}", source["digest"]),
            "Mismatched matrix source",
        )
    return info


def validate(info, commit, mode):
    check(
        isinstance(commit, str)
        and re.fullmatch("[0-9a-f]{40}", commit)
        and info.get("rustCommit") == commit
        and info.get("webCommit") == commit
        and mode in {"build", "package", "update"}
        and info.get("buildProfile") == mode
        and info.get("os") == "linux"
        and info.get("arch") == "x86_64"
        and info.get("apiVersion") == 2,
        "Packaged executable does not identify the selected source",
    )


def validate_predecessor(info, evidence):
    """Accept an independent receipt or a clean in-tree Devtool C build.

    The independent builder reconstructs frontend/ at the service revision.
    A multi-source matrix artifact needs its own original Devtool inputs.
    """
    commit = evidence.get("sourceCommit")
    mode = evidence.get("profile")
    check(
        evidence.get("dirty", False) is False
        and evidence.get("trackedSourceModified", False) is False
        and evidence.get("release", False) is False,
        "Expected an unmodified private build",
    )
    if "buildProfile" in evidence:
        check(
            mode == "config-rust-backend-origin-frontend"
            and evidence["buildProfile"] == "build"
            and evidence.get("commit") == commit
            and evidence.get("sources")
            == {"frontend": evidence.get("frontend"), "rust-backend": evidence.get("backend")},
            "Unexpected Devtool build profile",
        )
        mode = evidence["buildProfile"]
    validate(info, commit, mode)
    check(info.get("commit") == commit, "Previous executable commit mismatch")
    if any(k in evidence for k in ("webCommit", "sources", "dirty", "buildProfile")):
        sources = evidence.get("sources", {})
        check(
            evidence.get("dirty") is False
            and evidence.get("webCommit") == commit
            and set(sources) == {"frontend", "rust-backend"}
            and evidence.get("frontendSha256") == info.get("frontendSha256")
            and re.fullmatch("[0-9a-f]{64}", info.get("frontendSha256", "")),
            "Missing clean Devtool provenance",
        )
        for key, directory in (("frontend", "frontend"), ("rust-backend", "rust")):
            source = sources[key]
            check(
                isinstance(source, dict)
                and source.get("path") == directory
                and source.get("commit") == commit
                and re.fullmatch("[0-9a-f]{64}", source.get("digest", "")),
                "Unexpected Devtool source",
            )
    return commit


def stage(previous, root, current, history_sha=None):
    # Never run a supplied path on the host. First check the private copy,
    # then run --package-info in a separate read-only, offline container.
    check(previous.name == "codex-rc" and stat.S_ISREG(previous.lstat().st_mode), "Invalid predecessor")
    metadata = previous.with_name("package-info.json")
    evidence = load(previous.with_name("build-evidence.json"))
    report = load(metadata)
    older = validate_predecessor(report, evidence)
    check(older != current, "Previous commit must differ")
    check(
        subprocess.run(
            ["git", "--no-replace-objects", "merge-base", "--is-ancestor", older, current], check=False
        ).returncode
        == 0,
        "Previous commit is not an ancestor",
    )
    root.mkdir(mode=0o700)
    for source, expected in ((previous, "binarySha256"), (metadata, "packageInfoSha256")):
        target = root / source.name
        with source.open("rb") as file, target.open("xb") as staged:
            shutil.copyfileobj(file, staged)
        check(digest(target) == evidence.get(expected), "Predecessor digest mismatch")
    check(load(root / metadata.name) == report, "Predecessor report changed")
    if history_sha is not None:
        check(re.fullmatch("[0-9a-f]{64}", history_sha), "Missing trusted history digest")
        for name, expected in (
            ("build-evidence.json", history_sha),
            ("component-inventory.json", evidence["componentInventorySha256"]),
            ("notice-review.json", evidence["noticeReviewSha256"]),
        ):
            source = previous.with_name(name)
            meta = source.lstat()
            check(stat.S_ISREG(meta.st_mode) and meta.st_size <= 64 << 20, "Invalid report")
            with source.open("rb") as stream, (root / name).open("xb") as out:
                check(os.path.samestat(meta, os.fstat(stream.fileno())), "Previous report replaced")
                shutil.copyfileobj(stream, out)
            check(digest(root / name) == expected, "Previous report changed")
        check(load(root / "build-evidence.json") == evidence, "Wrong previous build evidence")
    (root / previous.name).chmod(0o500)


def embedded(report, source):
    """Recompute the public payload independently from the isolated build tree."""
    assets = source / "frontend/dist"
    files = sorted(
        (p for p in assets.rglob("*") if p.is_file()), key=lambda p: p.relative_to(assets).as_posix()
    )
    tree = sha256()
    for file in files:
        check(not file.is_symlink(), "Unexpected public asset link")
        tree.update(file.relative_to(assets).as_posix().encode() + b"\0" + bytes.fromhex(digest(file)))
    check(
        files
        and report.get("frontendFiles") == len(files)
        and report.get("frontendSha256") == tree.hexdigest(),
        "Embedded assets do not match",
    )
    check(report.get("exampleSha256") == digest(source / "examples/rust-rc.toml"), "Wrong embedded example")
    check(
        report.get("updateKeySha256") == digest(source / "scripts/github-release.pub"),
        "Wrong embedded public key",
    )
    check(report.get("webVersion") == load(source / "frontend/package.json")["version"], "Wrong Web version")
    check(
        report.get("commit") == report["rustCommit"]
        and re.fullmatch(r"\d+\.\d+\.\d+(\.\d+)?", report.get("sqliteVersion", "")),
        "Wrong release metadata",
    )


def attest(root):
    report = root / "package-info.json"
    info = load(report)
    commit = os.environ["CODEX_RC_RUST_COMMIT"]
    mode = os.environ["CODEX_RC_BUILD_PROFILE"]
    check(os.environ["CODEX_RC_WEB_COMMIT"] == commit, "Web source mismatch")
    validate(info, commit, mode)
    embedded(info, Path(__file__).resolve().parents[1])
    evidence = dict(
        sourceCommit=commit,
        binarySha256=digest(root / "codex-rc"),
        packageInfoSha256=digest(report),
        profile=mode,
        componentInventorySha256=digest(root / "component-inventory.json"),
        noticeReviewSha256=digest(root / "notice-review.json"),
        release=False,
    )
    if receipt := os.environ.get("WEB_SOURCE_SHA256"):
        check(mode == "package", "Unexpected Web source receipt")
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from rust_baseline_source import check_handoff
        from rust_linux_candidate import workbench

        prior = root.parent / "previous"
        evidence["webBaseline"] = check_handoff(
            prior, receipt, commit, os.environ["PREVIOUS_COMMIT"], workbench(prior / "frontend/dist")
        )
    if mode == "update":
        previous = root.parent / "previous"
        old = load(previous / "package-info.json")
        check(old["rustCommit"] != commit, "Unchanged update source")
        evidence["previousCommit"] = old["rustCommit"]
        evidence["previousBinarySha256"] = digest(previous / "codex-rc")
        evidence["previousPackageInfoSha256"] = digest(previous / "package-info.json")
        if history := os.environ.get("PREVIOUS_EVIDENCE_SHA256"):
            check(digest(previous / "build-evidence.json") == history, "Previous evidence changed")
            evidence["previousEvidenceSha256"] = history
    with (root / "build-evidence.json").open("x", encoding="utf-8") as stream:
        print(json.dumps(evidence, separators=(",", ":")), file=stream)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    prev = commands.add_parser("stage")
    prev.add_argument("binary", type=Path)
    prev.add_argument("root", type=Path)
    prev.add_argument("commit")
    prev.add_argument("--history-sha256", help="Trusted evidence digest for an already marked release")
    target = commands.add_parser("attest")
    target.add_argument("root", type=Path)
    args = parser.parse_args()
    if args.action == "stage":
        stage(args.binary, args.root, args.commit, args.history_sha256)
    else:
        attest(args.root)


if __name__ == "__main__":
    try:
        main()
    except (OSError, TypeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"Build evidence rejected ({type(exc).__name__})") from None
