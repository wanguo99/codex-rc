"""Assemble the private Rust Linux archive from independently selected service and Web commits."""

import argparse
from configparser import Error as ConfigError
from contextlib import nullcontext
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[2]
COMMIT = re.compile("[0-9a-f]{40}")
SHA256 = re.compile("[0-9a-f]{64}")


class Rejected(ValueError):
    """Safe diagnostic for the command line."""


def require(ok, message):
    if not ok:
        raise Rejected(message)


def check_package(info, service, web, tree, count):
    """Keep P6-03 package checks, with a separate identifier for the selected Web."""
    require(
        COMMIT.fullmatch(service)
        and COMMIT.fullmatch(web)
        and info["commit"] == info["rustCommit"] == service
        and info["webCommit"] == web
        and info["os"] == "linux"
        and info["arch"] == "x86_64"
        and info["buildProfile"] in {"package", "update", "build"}
        and info["apiVersion"] == 2
        and info["coreSessionsOnly"] is True
        and info["frontendSha256"] == tree
        and info["frontendFiles"] == count
        and SHA256.fullmatch(info["exampleSha256"])
        and SHA256.fullmatch(info["updateKeySha256"])
        and re.fullmatch(r"\d+\.\d+\.\d+(?:\.\d+)?", info["sqliteVersion"]),
        "Invalid Linux package or mismatched Web",
    )


def check_evidence(evidence, info, binary, package, digest):
    require(
        evidence["sourceCommit"] == info["rustCommit"]
        and evidence["webCommit"] == info["webCommit"]
        and evidence["profile"] == info["buildProfile"]
        and evidence["binarySha256"] == binary
        and evidence["packageInfoSha256"] == package
        and evidence["frontendSha256"] == info["frontendSha256"]
        and evidence.get("trackedSourceModified", False) is False
        and (info["buildProfile"] == "build" or evidence.get("dirty", False) is False),
        "Invalid build evidence",
    )
    sources = evidence["sources"]
    frontend = "rust-frontend" if "rust-frontend" in sources else "frontend"
    require(set(sources) == {"rust-backend", frontend}, "Wrong source selection")
    other_locks = set(evidence["locks"])
    for name, folder, commit, manifests in (
        ("rust-backend", "rust", info["rustCommit"], ("Cargo.toml", "Cargo.lock")),
        (frontend, "frontend", info["webCommit"], ("package.json", "package-lock.json")),
    ):
        origin = sources[name]
        require(
            origin["commit"] == commit
            and origin["path"] in {name, folder}
            and SHA256.fullmatch(origin["digest"])
            and ("tree" not in origin or COMMIT.fullmatch(origin["tree"])),
            "Invalid source identity",
        )
        for filename in manifests:
            lock = name + "/" + filename
            require(evidence["locks"][lock] == digest(ROOT / folder / filename), "Lock drift")
            other_locks.remove(lock)
    require(
        other_locks
        <= {
            "requirements.lock",
            "requirements-dev.txt",
            "requirements-test.txt",
            "requirements-package-probe.txt",
        }
        and all(digest(ROOT / lock) == evidence["locks"][lock] for lock in other_locks),
        "Unexpected or changed common lock",
    )
    if evidence["profile"] == "update":
        require(
            COMMIT.fullmatch(evidence["previousCommit"])
            and evidence["previousCommit"] != info["rustCommit"]
            and COMMIT.fullmatch(evidence["previousWebCommit"])
            and SHA256.fullmatch(evidence["previousBinarySha256"])
            and evidence["previousBinarySha256"] != binary,
            "Invalid update predecessor",
        )
    else:
        require(
            not {"previousCommit", "previousWebCommit", "previousBinarySha256"}.intersection(evidence),
            "Unexpected update predecessor",
        )


def check_history(evidence, inventory, review, manifest, origins, fingerprints):
    # The inventory's previousCommit describes the previous Web asset tree.
    # A service-only update does not pass an additional copy of the same tree to Cargo.
    prior = evidence.get("previousWebCommit")
    if prior == evidence["webCommit"]:
        prior = None
    for record in (inventory, review):
        require(
            record["packageSha256"] == evidence["binarySha256"]
            and record["commit"] == evidence["sourceCommit"]
            and record["webCommit"] == evidence["webCommit"]
            and record["previousCommit"] == prior
            and record["requiresManualReview"] is True,
            "Report identity mismatch",
        )
    expected = {"current", "previous"} if prior else {"current"}
    require(set(inventory["frontend"]) == expected, "Invalid previous Web inventory")
    if manifest is not None:
        require(
            prior
            and manifest["previousCommit"] == prior
            and manifest["previousIndexSha256"] == inventory["frontend"]["previous"]["indexSha256"]
            and inventory["previousAssets"] == origins,
            "Invalid retention evidence",
        )
    else:
        expected = dict.fromkeys(fingerprints, "shared") if prior else {}
        require(
            (not prior or expected) and inventory["previousAssets"] == expected,
            "Unaccounted retained assets",
        )


def check_reports(bundle, data, info, checks, size, files, hashes):
    evidence, inv, review = (bundle.document(data[p]) for p in ("build-evidence.json", *bundle.REPORTS))
    check_evidence(evidence, info, checks["codex-rc"], checks["package-info.json"], bundle.digest)
    origins, manifest = bundle.retained(files, info["webCommit"])
    check_history(evidence, inv, review, manifest, origins, filter(bundle.FINGERPRINT.fullmatch, hashes))
    rust, web = inv["rust"], inv["frontend"]["current"]
    require(
        inv["packageBytes"] == size
        and inv["embedded"] == hashes
        and inv["native"]["sqlite"]["VERSION"] == info["sqliteVersion"]
        and rust["target"] == "x86_64-unknown-linux-gnu"
        and rust["version"] == info["version"]
        and rust["lockSha256"] == bundle.digest(ROOT / "rust/Cargo.lock")
        and web["version"] == info["webVersion"]
        and web["lockSha256"] == bundle.digest(ROOT / "frontend/package-lock.json")
        and web["indexSha256"] == hashes["index.html"],
        "Invalid component inventory",
    )
    for key, suffix in (("webCode", (".css", ".js")), ("fonts", ".woff2"), ("notices", "-license.txt")):
        require(
            inv[key] == {k: v for k, v in hashes.items() if k.endswith(suffix)},
            "Component files differ from workbench",
        )
    bundle.check_notices(inv, review)


def sums(names, checks):
    return "".join(f"{checks[name]}  {name}\n" for name in names).encode("ascii")


def inputs(bundle, candidate, files, service, web):
    binary = candidate / "codex-rc"
    with bundle.regular(binary) as stream:
        require(os.fstat(stream.fileno()).st_mode & 0o111, "Candidate is not executable")
        header = stream.read(64)
        require(
            len(header) == 64
            and header[:7] == b"\x7fELF\x02\x01\x01"
            and struct.unpack_from("<HH", header, 16) == (3, 62),
            "Expected Linux x64 PIE",
        )
    data = {name: bundle.read(candidate / name, 64 << 20) for name in (*bundle.INPUTS[1:], *bundle.REPORTS)}
    checks = {binary.name: bundle.digest(binary), **{k: bundle.sha(v) for k, v in data.items()}}
    info = bundle.document(data["package-info.json"])
    hashes = {name: bundle.sha(body) for name, body in files.items()}
    check_package(info, service, web, bundle.web_digest(hashes), len(hashes))
    bundle.check_sources(info, ROOT)
    check_reports(bundle, data, info, checks, binary.stat().st_size, files, hashes)
    template = bundle.read(ROOT / "examples/rust-rc.toml")
    require(bundle.sha(template) == info["exampleSha256"], "Changed service template")
    bundle.check_template(template)
    data["rust-rc.toml.example"] = template
    data["rust-rc.service"] = bundle.read(ROOT / "examples/rust-rc.service")
    bundle.check_service(data["rust-rc.service"])
    data["README.md"] = (
        bundle.release_guide(ROOT, service)
        + (
            f"\n## 构建来源\n\nRust 服务提交为 {service}。\n\n"
            f"[Web 源码](https://github.com/wanguo99/codex-rc/archive/{web}.tar.gz)的提交为 {web}。\n"
            "请按 build-evidence.json 中的来源目录、提交和依赖锁核对两份源码。\n"
        ).encode()
    )
    checks.update({name: bundle.sha(body) for name, body in data.items()})
    data["SHA256SUMS"] = sums(bundle.MEMBERS[:-1], checks)
    checks["SHA256SUMS"] = bundle.sha(data["SHA256SUMS"])
    return binary, data, checks


def unpack(bundle, folder, binary, data, checks, dest):
    """Verify canonical USTAR bytes, then extract only checked, fixed member names."""
    bundle.verify(folder, binary, data, checks)
    with bundle.regular(folder / bundle.ARCHIVE) as source, tarfile.open(fileobj=source, mode="r:gz") as tar:
        for expected, member in zip(bundle.members(binary, data), tar, strict=True):
            require(
                member.isfile()
                and member.name == expected.name
                and member.size == expected.size
                and member.mode == expected.mode,
                "Unexpected archive member",
            )
            path = dest / expected.name
            with tar.extractfile(member) as src, path.open("xb") as out:
                shutil.copyfileobj(src, out)
            path.chmod(0o500 if path.name == binary.name else 0o400)
            require(bundle.digest(path) == checks[path.name], "Unpacked member mismatch")
    return dest / binary.name


def exercise(bundle, probe, extracted, files, checks, data, scratch):
    require(bundle.package_info(extracted) == data["package-info.json"], "Executable report mismatch")
    template = probe.config_template(extracted, development=False)
    require(template == data["rust-rc.toml.example"], "Template mismatch")
    with probe.service(extracted, scratch, template) as (origins, port, cert, native):
        results = probe.verify_service(origins, port, cert, files)
        require(
            len(results) == 2
            and results[0] == results[1]
            and native
            == {
                "origins": len(origins),
                "status": "verified",
                "assetsPerOrigin": results[0][0],
                "anonymousTargets": 401,
                "anonymousEvents": 403,
            },
            "Native service report mismatch",
        )
    require(bundle.digest(extracted) == checks[extracted.name], "Changed unpacked service")
    return dict(**native, encodingsPerOrigin=results[0][1])


def assemble(candidate, dist, service, web, verify_only=False):
    # Only the isolated assembly checkout contains the pinned P6-03 helper modules.
    scripts = ROOT / "scripts"
    for path in (scripts / "rust_linux_candidate.py", scripts / "test_rust_release_probe.py"):
        require(path.is_file() and path.resolve() == path, "Missing isolated Rust candidate tools")
    sys.path.insert(0, str(scripts))
    import rust_linux_candidate as bundle
    import test_rust_release_probe as probe

    try:
        return verify_candidate(bundle, probe, candidate, dist, service, web, verify_only)
    except bundle.Rejected as exc:
        raise Rejected(str(exc)) from exc


def verify_candidate(bundle, probe, candidate, dist, service, web, verify_only):
    scratch = bundle.offline()
    output = bundle.directory(candidate)
    require(not output.is_relative_to("/tmp"), "Invalid output")
    if not verify_only:
        require(
            not any(os.path.lexists(output / p) for p in (bundle.ARCHIVE, bundle.OUTER, "SHA256SUMS")),
            "Refusing to replace a previous result",
        )
    files = bundle.workbench(dist)
    binary, data, checks = inputs(bundle, output, files, service, web)
    staging = nullcontext(output) if verify_only else tempfile.TemporaryDirectory(dir=output)
    with staging as stage, tempfile.TemporaryDirectory(dir=scratch) as tmp:
        folder = Path(stage)
        checksum = folder / "SHA256SUMS"
        expected = sums((*bundle.INPUTS, *bundle.REPORTS), checks)
        if not verify_only:
            with checksum.open("xb") as stream:
                stream.write(expected)
            bundle.write_archive(folder, binary, data)
        body = bundle.read(checksum, 4096)
        bundle.check_sums(body, checks)
        require(body == expected, "Incomplete input checksums")
        extracted = unpack(bundle, folder, binary, data, checks, Path(tmp))
        result = exercise(bundle, probe, extracted, files, checks, data, Path(tmp))
        require(bundle.workbench(dist) == files, "Changed probe inputs")
        for name in (*bundle.INPUTS, *bundle.REPORTS):
            require(bundle.digest(output / name) == checks[name], "Changed candidate input")
        bundle.verify(folder, binary, data, checks)
        require(bundle.read(checksum, 4096) == expected, "Changed input checksums")
        if not verify_only:
            target = output / checksum.name
            os.link(checksum, target)
            try:
                bundle.publish(folder, output)
            except OSError:
                if os.path.samestat(checksum.lstat(), target.lstat()):
                    target.unlink()
                raise
    return dict(**result, members=len(bundle.MEMBERS), archiveSha256=bundle.digest(output / bundle.ARCHIVE))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--web-commit", required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        result = assemble(args.candidate, args.dist, args.commit, args.web_commit, args.verify)
    except Rejected as exc:
        parser.exit(1, f"Private Rust candidate rejected. {exc}\n")
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        EOFError,
        ConfigError,
        HTTPException,
        tarfile.TarError,
        zlib.error,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(1, f"Private Rust candidate rejected ({type(exc).__name__}).\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
