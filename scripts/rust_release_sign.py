"""Sign or verify an already tested Linux Rust update, entirely offline.

sign CANDIDATE OUT --previous PREVIOUS_EXE --commit SHA --version V --public-key PUB --key KEY
verify OUT --previous PREVIOUS_EXE --commit SHA --version V --public-key PUB

Use only a trusted, successful container-build-rust.sh update output. The builder
checks the clean checkout, Git ancestry, previous executable, tests and package
probe. This post-build step never executes either binary or rebuilds the tarball.
PREVIOUS_EXE needs its adjacent package-info.json and build-evidence.json.
For a private rehearsal only, a clean in-tree Devtool C build can also be
the previous service. Verify its separate integration receipts before handoff.
Use --archive-dir DIR when rust_linux_candidate.py put the archive and its
checksum outside CANDIDATE. The original tested files must remain in CANDIDATE.

Default mode signs a private update. Add --tag vV --source-root ROOT to both
commands to rehearse tag checks against a trusted source export. Neither mode
creates a tag, grants publication authority, contacts GitHub or installs files.
For a tested tag handoff use rust_linux_gate.py check, sign and verify with
the approval digest supplied by the trusted check job.
"""

import argparse
import ast
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import tarfile
import tomllib
import zlib

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


CANDIDATE = "codex-rc-rust-candidate.tar.gz"
STEM = "codex-rc-rust-linux-amd64"
ARCHIVE = STEM + ".tar.gz"
MANIFEST = STEM + ".json"
SIGNATURE = MANIFEST + ".sig"
SUMS = "SHA256SUMS"
OUTPUTS = {ARCHIVE, SUMS, MANIFEST, SIGNATURE}
BINARY = "codex-rc"
INFO = "package-info.json"
EVIDENCE = "build-evidence.json"
INVENTORY = "component-inventory.json"
REVIEW = "notice-review.json"
TESTED = (BINARY, INFO, EVIDENCE, INVENTORY, REVIEW)
LIMIT = 160 * 1024 * 1024
SMALL = 16384
MEMBERS = {
    BINARY: LIMIT,
    INFO: 65536,
    EVIDENCE: 65536,
    INVENTORY: 16 * 1024 * 1024,
    REVIEW: 64 * 1024 * 1024,
    "README.md": 1024 * 1024,
    "rust-rc.toml.example": 1024 * 1024,
    "rust-rc.service": 65536,
    SUMS: SMALL,
}
SHA = re.compile("[0-9a-f]{40}")
DIGEST = re.compile("[0-9a-f]{64}")
VERSION = re.compile(r"(0|[1-9]\d{0,6})\.(0|[1-9]\d{0,6})\.(0|[1-9]\d{0,6})(?:-rc(\.[0-9]{1,6})?)?", re.ASCII)


class ReleaseError(ValueError):
    """A bounded diagnostic safe to show to a build operator."""


def require(condition, message):
    if not condition:
        raise ReleaseError(message)


def version_key(value):
    match = isinstance(value, str) and VERSION.fullmatch(value)
    require(match, "Invalid version")
    major, minor, patch, rc = match.groups()
    return int(major), int(minor), int(patch), "-rc" not in value, int(rc[1:] if rc else 0)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def document(raw):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "Duplicate JSON field")
        return obj

    def invalid(_):
        raise ValueError("Invalid JSON number")

    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)
    require(isinstance(value, dict), "Expected JSON object")
    return value


def directory(path):
    require(path.is_dir() and path.resolve() == Path(os.path.abspath(path)), "Unsafe directory")


def read(path, limit=SMALL, *, key=None, hash_only=False):
    """Bound the read on the same non-followed descriptor used for validation."""
    directory(path.parent)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(fd)
        require(
            stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and 0 < before.st_size <= limit,
            "Unsafe or oversized input",
        )
        if key is not None:
            require(
                before.st_uid == os.geteuid() and not before.st_mode & (0o077 if key == "private" else 0o022),
                "Unsafe signing key permissions",
            )
        if hash_only:
            result = stream_digest(stream, before.st_size)
        else:
            result = stream.read(before.st_size)
            require(len(result) == before.st_size, "Truncated input")
        after = os.fstat(fd)
        require(
            not stream.read(1)
            and before.st_ctime_ns == after.st_ctime_ns
            and before.st_size == after.st_size,
            "Changed input",
        )
        return result


def stream_digest(stream, length):
    result = hashlib.sha256()
    while length:
        chunk = stream.read(min(length, 1024 * 1024))
        require(chunk, "Truncated input")
        result.update(chunk)
        length -= len(chunk)
    return result.hexdigest()


def load_public_key(path):
    pem = read(path, key="public")
    key = serialization.load_pem_public_key(pem)
    require(isinstance(key, Ed25519PublicKey), "Expected Ed25519 public key")
    canonical = key.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    require(canonical == pem, "Expected a single PEM public key")
    return key, digest(pem)


def checksum(name, sha):
    return f"{sha}  {name}\n".encode("ascii")


def unpack(archive):
    """Read fixed ustar members, including both zero blocks and gzip CRC.

    The Rust builder emits plain ustar. Reading each header separately rejects
    extension records, aliases and hidden extra files before any extraction.
    """
    members = {}
    hashes = {}
    total = 0
    with gzip.GzipFile(fileobj=io.BytesIO(archive), mode="rb") as stream:
        for expected in MEMBERS:
            header = stream.read(512)
            require(len(header) == 512 and header[257:263] == b"ustar\0", "Expected ustar member")
            item = tarfile.TarInfo.frombuf(header, "ascii", "strict")
            name = item.name
            total += item.size
            require(
                name == expected
                and item.type == tarfile.REGTYPE
                and not item.linkname
                and 0 < item.size <= MEMBERS[name]
                and total <= LIMIT
                and item.uid == item.gid == item.mtime == 0
                and item.uname == item.gname == "root"
                and item.mode == (0o755 if name == BINARY else 0o644),
                "Unexpected archive member",
            )
            if name == BINARY:
                hashes[name] = stream_digest(stream, item.size)
                binary_size = item.size
            else:
                raw = stream.read(item.size)
                require(len(raw) == item.size, "Truncated metadata")
                members[name] = raw
                hashes[name] = digest(raw)
            padding = -item.size % 512
            require(stream.read(padding) == bytes(padding), "Invalid member padding")
        tail = stream.read(tarfile.RECORDSIZE + 1025)
        require(
            1024 <= len(tail) <= tarfile.RECORDSIZE + 1024 and len(tail) % 512 == 0 and not any(tail),
            "Unexpected archive trailer",
        )
    inner = b"".join(checksum(name, sha) for name, sha in hashes.items() if name != SUMS)
    require(members[SUMS] == inner, "Inner checksum mismatch")
    return members, hashes, binary_size


def devtool_profile(info, evidence, previous_size):
    # Keep the signer independent of builder code and the supplied source tree.
    # Devtool's profile names a configuration, not the binary's build mode.
    commit = info["rustCommit"]
    sources = evidence.get("sources")
    require(
        previous_size is not None
        and evidence.get("profile") == "config-rust-backend-origin-frontend"
        and evidence.get("buildProfile") == "build"
        and evidence.get("dirty") is False
        and evidence.get("release", False) is False
        and evidence.get("commit") == evidence.get("webCommit") == info.get("commit") == commit
        and type(evidence.get("binaryBytes")) is int
        and evidence["binaryBytes"] == previous_size
        and evidence.get("frontendSha256") == info.get("frontendSha256")
        and isinstance(evidence.get("frontendSha256"), str)
        and DIGEST.fullmatch(evidence["frontendSha256"])
        and isinstance(evidence.get("snapshot"), str)
        and DIGEST.fullmatch(evidence["snapshot"])
        and re.fullmatch("sha256:[0-9a-f]{64}", str(evidence.get("image")))
        and re.fullmatch("[0-9]{8}T[0-9]{6}Z-[0-9a-f]{32}", str(evidence.get("run")))
        and sources == {"frontend": evidence.get("frontend"), "rust-backend": evidence.get("backend")},
        "Expected a clean in-tree Devtool C predecessor for a private update",
    )
    for key, path in (("frontend", "frontend"), ("rust-backend", "rust")):
        source = sources[key]
        require(
            isinstance(source, dict)
            and source.get("commit") == commit
            and source.get("path") == path
            and isinstance(source.get("digest"), str)
            and DIGEST.fullmatch(source["digest"]),
            "Incorrect Devtool predecessor source",
        )
    return evidence["buildProfile"]


def validate_package(info, evidence, binary_hash, info_hash, *, private_previous_size=None):
    commit = info["rustCommit"]
    version_key(info["version"])
    profile = evidence["profile"]
    if any(key in evidence for key in ("buildProfile", "sources", "dirty", "webCommit")):
        profile = devtool_profile(info, evidence, private_previous_size)
    require(
        SHA.fullmatch(commit)
        and info.get("commit", commit) == info["webCommit"] == evidence["sourceCommit"] == commit
        and info["buildProfile"] == profile
        and info["buildProfile"] in ("build", "package", "update")
        and info["os"] == "linux"
        and info["arch"] == "x86_64"
        and type(info["apiVersion"]) is int
        and info["apiVersion"] == 2
        and info["coreSessionsOnly"] is True
        and type(info["schemaVersion"]) is int
        and info["schemaVersion"] > 0
        and evidence["binarySha256"] == binary_hash
        and evidence["packageInfoSha256"] == info_hash
        and evidence.get("trackedSourceModified", False) is False,
        "Build evidence mismatch",
    )


def _predecessor(previous, *, private):
    require(previous.name == BINARY, "Expected previous codex-rc")
    raw = read(previous.with_name(INFO), MEMBERS[INFO])
    old = document(raw)
    receipt = read(previous.with_name(EVIDENCE), MEMBERS[EVIDENCE])
    evidence = document(receipt)
    binary_hash = read(previous, LIMIT, hash_only=True)
    validate_package(
        old,
        evidence,
        binary_hash,
        digest(raw),
        private_previous_size=previous.stat().st_size if private else None,
    )
    return old, binary_hash, digest(raw), digest(receipt)


def predecessor(previous):
    return _predecessor(previous, private=True)[:3]


def audit_reports(members, info, previous, binary_hash, binary_size):
    inventory = document(members[INVENTORY])
    review = document(members[REVIEW])
    for report in (inventory, review):
        require(
            report["commit"] == info["commit"]
            and report["previousCommit"] == previous
            and report["packageSha256"] == binary_hash
            and report["requiresManualReview"] is True,
            "Review belongs to a different build",
        )
    require(
        type(inventory["packageBytes"]) is int
        and inventory["packageBytes"] == binary_size
        and inventory["rust"]["target"] == "x86_64-unknown-linux-gnu"
        and inventory["rust"]["version"] == info["version"]
        and inventory["frontend"]["current"]["version"] == info["webVersion"]
        and inventory["native"]["sqlite"]["VERSION"] == info["sqliteVersion"]
        and review["missingTexts"] == [],
        "Incomplete or inconsistent review",
    )
    # Use the same path, NUL, raw SHA-256 stream as web::assets::package_info.
    assets = inventory["embedded"]
    require(
        isinstance(assets, dict)
        and "index.html" in assets
        and "sw.js" in assets
        and type(info["frontendFiles"]) is int
        and len(assets) == info["frontendFiles"],
        "Embedded file inventory mismatch",
    )
    tree = hashlib.sha256()
    for name, sha in sorted(assets.items()):
        require("\0" not in name and DIGEST.fullmatch(sha), "Malformed embedded file record")
        tree.update(name.encode("utf-8") + b"\0" + bytes.fromhex(sha))
    require(tree.hexdigest() == info["frontendSha256"], "Embedded file digest mismatch")


def manifest(archive, previous, commit, version, tag, key_hash, candidate=None):
    """Derive every signed field from the actual inputs and explicit expectations."""
    rank = version_key(version)
    require(SHA.fullmatch(commit) and tag in (None, "v" + version), "Unexpected commit or tag")
    old, prior_binary, prior_info, prior_evidence = _predecessor(previous, private=tag is None)
    prior = old["rustCommit"]
    old_rank = version_key(old["version"])
    require(prior != commit and rank >= old_rank, "Wrong predecessor or downgrade")
    # Match the Rust installer's Source::Github policy. A private rebuild
    # can keep the version when its commit changes.
    require(tag is None or rank > old_rank, "A tagged update must increase the version")
    members, hashes, binary_size = unpack(archive)
    if candidate is not None:
        for name in TESTED:
            require(
                read(candidate / name, MEMBERS[name], hash_only=True) == hashes[name],
                "Archive differs from tested build",
            )
        # The outer build receipt predates the three public files added by
        # the assembler. It is distinct from the archive's inner SHA256SUMS.
        lines = read(candidate / SUMS).splitlines(keepends=True)
        require(
            sorted(lines) == sorted(checksum(name, hashes[name]) for name in TESTED),
            "Tested build checksum mismatch",
        )
    info = document(members[INFO])
    evidence = document(members[EVIDENCE])
    validate_package(info, evidence, hashes[BINARY], hashes[INFO])
    if "previousEvidenceSha256" in evidence:
        require(
            evidence["previousEvidenceSha256"] == prior_evidence
            and evidence.get("previousPackageInfoSha256") == prior_info,
            "Previous build evidence mismatch",
        )
    require(
        info["buildProfile"] == "update"
        and info["commit"] == commit
        and info["version"] == version
        and info["schemaVersion"] == old["schemaVersion"]
        and info.get("previousCommit", prior) == evidence["previousCommit"] == prior
        and evidence["previousBinarySha256"] == prior_binary
        and evidence.get("previousPackageInfoSha256", prior_info) == prior_info
        and info["exampleSha256"] == hashes["rust-rc.toml.example"]
        and f"https://github.com/wanguo99/codex-rc/archive/{commit}.tar.gz".encode() in members["README.md"]
        and DIGEST.fullmatch(info["updateKeySha256"]),
        "Update identity mismatch",
    )
    version_key(info["webVersion"])
    audit_reports(members, info, prior, hashes[BINARY], binary_size)
    channel = "private"
    if tag is not None:
        require(
            info["webVersion"] == version
            and info["updateKeySha256"] == key_hash
            and old.get("updateKeySha256") == key_hash,
            "Tagged update key or Web version mismatch",
        )
        channel = "preview" if "-rc" in version else "stable"
    return {
        "format": 2,
        "runtime": "rust",
        "platform": "linux-amd64",
        "version": version,
        "commit": commit,
        "previous": prior,
        "schema": info["schemaVersion"],
        "sha256": digest(archive),
        "size": len(archive),
        "binary": hashes[BINARY],
        "previousBinary": prior_binary,
        "packageInfoSha256": hashes[INFO],
        "previousPackageInfoSha256": prior_info,
        "channel": channel,
        "tag": tag,
    }


def release_plan(data, source_root, key_hash):
    """These are offline channel decisions, never a GitHub publish action."""
    tag = data["tag"]
    require((tag is None) == (source_root is None), "Supply --tag and --source-root together")
    channel = "private" if tag is None else ("preview" if "-rc" in data["version"] else "stable")
    require(
        tag in (None, "v" + data["version"]) and data["channel"] == channel,
        "Release channel disagrees with version or tag",
    )
    plan = {
        "manifest": data,
        "mode": "private" if tag is None else "hypothetical-tag",
        "publish": False,
        "latest": data["channel"] == "stable",
        "prerelease": data["channel"] == "preview",
    }
    if tag is None:
        return plan
    rust = tomllib.loads(read(source_root / "rust/Cargo.toml", 65536).decode("utf-8"))
    frontend = document(read(source_root / "frontend/package.json", 65536))
    api = document(read(source_root / "docs/api-v2.json", 16 * 1024 * 1024))
    # Parse the export as data. A string in a comment or docstring does not
    # establish the Python version, and importing a release input is unsafe.
    python = ast.parse(read(source_root / "backend/codex_rc/__init__.py").decode("utf-8"))
    versions = [
        ast.literal_eval(node.value)
        for node in python.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets)
    ]
    version = data["version"]
    require(
        versions == [version]
        and rust["package"]["version"] == frontend["version"] == api["info"]["version"] == version
        and digest(read(source_root / "scripts/github-release.pub")) == key_hash,
        "Tag, source versions or signing key disagree",
    )
    notes = read(source_root / "docs/releases" / (tag + ".md"), 1024 * 1024).decode("utf-8")
    require(notes.strip(), "Missing release notes")
    url = f"https://github.com/wanguo99/codex-rc/archive/{data['commit']}.tar.gz"
    return {**plan, "sourceUrl": url, "notes": f"{notes}\n\n[下载此版本对应源码及构建脚本]({url})\n"}


def write_bundle(output, files):
    """Reserve an empty private directory, creating the signature last."""
    directory(output.parent)
    output.mkdir(mode=0o700)
    created = []
    try:
        for name, data in files.items():
            path = output / name
            with path.open("xb") as stream:
                created.append(path)
                os.fchmod(stream.fileno(), 0o600)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
    except BaseException:
        for path in reversed(created):
            path.unlink()
        output.rmdir()
        raise


def sign(
    candidate,
    output,
    *,
    previous,
    key,
    public_key,
    commit,
    version,
    tag=None,
    source_root=None,
    archive_dir=None,
    approved_manifest=None,
):
    require(not os.path.lexists(output), "Output already exists")
    require(not output.resolve().is_relative_to("/tmp"), "Expected private output directory")
    trusted, key_hash = load_public_key(public_key)
    archive_dir = archive_dir or candidate
    archive = read(archive_dir / CANDIDATE, LIMIT)
    require(
        read(archive_dir / (CANDIDATE + ".sha256")) == checksum(CANDIDATE, digest(archive)),
        "Candidate digest mismatch",
    )
    data = manifest(archive, previous, commit, version, tag, key_hash, candidate)
    if approved_manifest is not None:
        require(encoded(data) == encoded(approved_manifest), "Tested manifest changed before signing")
    plan = release_plan(data, source_root, key_hash)
    private = serialization.load_pem_private_key(read(key, key="private"), password=None)
    require(
        isinstance(private, Ed25519PrivateKey) and private.public_key() == trusted,
        "Expected matching Ed25519 signer",
    )
    raw = encoded(data)
    signature = private.sign(raw)
    trusted.verify(signature, raw)
    write_bundle(
        output,
        {
            ARCHIVE: archive,
            SUMS: checksum(ARCHIVE, data["sha256"]),
            MANIFEST: raw,
            SIGNATURE: signature,
        },
    )
    return plan


def verified_bundle(output, *, previous, public_key, commit, version, tag=None, source_root=None):
    """Return the exact four verified byte strings for a no-reopen handoff."""
    directory(output)
    require(set(os.listdir(output)) == OUTPUTS, "Expected exactly four release files")
    trusted, key_hash = load_public_key(public_key)
    raw = read(output / MANIFEST)
    signature = read(output / SIGNATURE, 64)
    require(len(signature) == 64, "Invalid signature length")
    trusted.verify(signature, raw)
    data = document(raw)
    require(type(data["size"]) is int and 0 < data["size"] <= LIMIT, "Invalid signed size")
    archive = read(output / ARCHIVE, data["size"])
    sha = digest(archive)
    sums = read(output / SUMS)
    require(
        len(archive) == data["size"] and sha == data["sha256"] and sums == checksum(ARCHIVE, sha),
        "Signed archive mismatch",
    )
    expected = manifest(archive, previous, commit, version, tag, key_hash)
    require(raw == encoded(expected), "Unexpected signed fields or release identity")
    files = {ARCHIVE: archive, SUMS: sums, MANIFEST: raw, SIGNATURE: signature}
    return release_plan(expected, source_root, key_hash), files


def verify(output, **options):
    plan, _ = verified_bundle(output, **options)
    return plan


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, allow_abbrev=False, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("sign", "verify"):
        command = commands.add_parser(action, allow_abbrev=False)
        if action == "sign":
            command.add_argument("candidate", type=Path)
            command.add_argument("--archive-dir", type=Path)
            command.add_argument("--key", type=Path, required=True)
        command.add_argument("output", type=Path)
        command.add_argument("--previous", type=Path, required=True)
        command.add_argument("--public-key", type=Path, required=True)
        command.add_argument("--commit", required=True)
        command.add_argument("--version", required=True)
        command.add_argument("--tag")
        command.add_argument("--source-root", type=Path)
    args = vars(parser.parse_args())
    operation = sign if args.pop("action") == "sign" else verify
    try:
        result = operation(**args)
    except ReleaseError as exc:
        parser.error(str(exc))
    except InvalidSignature:
        parser.error("Invalid Ed25519 signature")
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        EOFError,
        SyntaxError,
        RecursionError,
        UnsupportedAlgorithm,
        tarfile.TarError,
        zlib.error,
    ) as exc:
        parser.error(f"Invalid release input ({type(exc).__name__})")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
