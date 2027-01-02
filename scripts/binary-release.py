"""Sign a tested Linux archive or verify a private copy before executing any of its contents."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import tarfile
from pathlib import Path

ARCHIVE = "codex-rc-linux-amd64.tar.gz"
MANIFEST = "codex-rc-linux-amd64.json"
SIGNATURE = MANIFEST + ".sig"
LIMIT = 160 * 1024 * 1024
FILES = {"codex-rc", "README.md", "codex-rc.toml.example", "codex-rc.service", "evidence.json", "SHA256SUMS"}
VERSION = re.compile(r"(0|[1-9]\d{0,6})\.(0|[1-9]\d{0,6})\.(0|[1-9]\d{0,6})(?:-rc(\.[0-9]{1,6})?)?", re.ASCII)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def version(value):
    match = VERSION.fullmatch(value)
    check(match, "Invalid release version")
    major, minor, patch, rc = match.groups()
    return (int(major), int(minor), int(patch), "-rc" not in value, int(rc[1:] if rc else 0))


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def unpack(archive, binary):
    seen = set()
    total = 0
    with tarfile.open(archive, "r|gz") as package:
        for item in package:
            total += item.size
            check(
                item.name in FILES
                and item.name not in seen
                and item.isfile()
                and not item.sparse
                and 0 < item.size <= LIMIT
                and total <= LIMIT,
                "Unexpected archive member",
            )
            seen.add(item.name)
            if item.name == "codex-rc":
                with binary.open("xb") as dst, package.extractfile(item) as src:
                    while chunk := src.read(1024 * 1024):
                        dst.write(chunk)
            elif item.name == "evidence.json":
                check(item.size <= 1024 * 1024, "Oversized evidence")
                evidence = json.loads(package.extractfile(item).read())
    check(seen == FILES, "Incomplete release")
    resources = evidence["resources"]
    check(
        evidence["trackedSourceModified"] is False
        and evidence["buildPlatform"]["machine"] == "x86_64"
        and evidence["buildPlatform"]["system"] == "Linux"
        and evidence["commit"] == resources["commit"]
        and evidence["packageSha256"] == digest(binary)
        and evidence["packageBytes"] == binary.stat().st_size,
        "Candidate evidence mismatch",
    )
    return dict(resources, sqliteVersion=evidence["sqliteVersion"])


def sign(directory, key, release):
    import tempfile

    version(release)
    archive = directory / ARCHIVE
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / "program"
        resources = unpack(archive, binary)
        check(resources["version"] == release, "Version does not match embedded candidate")
        data = dict(
            format=1,
            platform="linux-amd64",
            version=release,
            commit=resources["commit"],
            previous=resources["previousCommit"],
            schema=resources["schemaVersion"],
            sha256=digest(archive),
            size=archive.stat().st_size,
            binary=digest(binary),
        )
    with (directory / MANIFEST).open("x") as out:
        json.dump(data, out, sort_keys=True)
    subprocess.run(
        [
            "/usr/bin/openssl",
            "pkeyutl",
            "-sign",
            "-rawin",
            "-inkey",
            key,
            "-in",
            directory / MANIFEST,
            "-out",
            directory / SIGNATURE,
        ],
        check=True,
        timeout=15,
    )


def copy_input(directory_fd, name, dst, limit, *, progress=None):
    fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory_fd)
    with os.fdopen(fd, "rb") as src, dst.open("xb") as out:
        info = os.fstat(fd)
        check(
            stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= limit,
            "Unsafe release input",
        )
        left = info.st_size
        while left:
            chunk = src.read(min(left, 1024 * 1024))
            check(chunk, "Truncated input")
            out.write(chunk)
            if progress:
                progress(out.tell())
            left -= len(chunk)
        check(not src.read(1), "Release changed during copy")


def read_public_key(public_key):
    """Check and read the same regular file, including at initial installation."""
    try:
        fd = os.open(public_key, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        raise ValueError("Unsafe or inaccessible release public key") from exc
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        check(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.geteuid()
            and not info.st_mode & 0o022
            and 0 < info.st_size <= 16384,
            "Unsafe release public key",
        )
        data = stream.read(16385)
        check(len(data) == info.st_size, "Release public key changed during read")
        return data


def verify_manifest(work, public_key):
    key = read_public_key(public_key)
    subprocess.run(
        [
            "/usr/bin/openssl",
            "pkeyutl",
            "-verify",
            "-rawin",
            "-pubin",
            "-inkey",
            "/dev/stdin",
            "-in",
            work / MANIFEST,
            "-sigfile",
            work / SIGNATURE,
        ],
        check=True,
        input=key,
        capture_output=True,
        timeout=15,
    )
    data = json.loads((work / MANIFEST).read_bytes())
    version(data["version"])
    check(
        data["format"] == 1
        and data["platform"] == "linux-amd64"
        and all(re.fullmatch("[0-9a-f]{40}", data[k]) for k in ("commit", "previous"))
        and data["commit"] != data["previous"]
        and type(data["schema"]) is int
        and type(data["size"]) is int
        and 0 < data["size"] <= LIMIT,
        "Invalid release manifest",
    )
    return data


def portable_web(info):
    return info.get("format") == 1 and all(
        re.fullmatch("[0-9a-f]{64}", info.get(field, ""))
        for field in ("frontendSha256", "currentIndexSha256")
    )


def upgrade_mode(data, current):
    """Classify a verified manifest. Only the tested predecessor can update unattended."""
    if data["schema"] != current["schemaVersion"] or data["commit"] == current["commit"]:
        return None
    old = version(current["version"]) if current.get("version") else None
    new = version(data["version"])
    if old and new < old:
        return None
    if data["previous"] == current["commit"]:
        return "exact"
    # A packaged maintenance build can share the release number but have different
    # lazy chunks. Limit this manual path to the next stable patch in the same series.
    if (
        old
        and old[3]
        and new[3]
        and old[:2] == new[:2]
        and new[2] == old[2] + 1
        and re.fullmatch("[0-9a-f]{40}", current["commit"])
        and portable_web(current)
    ):
        return "refresh"
    return None


def prepare(source, work, key, current, inspect, expected=None, *, allow_refresh=False):
    fd = os.open(source, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for name in (MANIFEST, SIGNATURE):
            copy_input(fd, name, work / name, 16384)
        data = verify_manifest(work, key)
        mode = upgrade_mode(data, current)
        check(mode == "exact" or (allow_refresh and mode == "refresh"), "Incompatible release")
        if expected is not None:
            check(data["version"] == expected, "Release tag mismatch")
        archive = work / ARCHIVE
        copy_input(fd, ARCHIVE, archive, data["size"])
    finally:
        os.close(fd)
    check(
        archive.stat().st_size == data["size"] and digest(archive) == data["sha256"],
        "Archive digest mismatch",
    )
    binary = work / "verified"
    evidence = unpack(archive, binary)
    check(digest(binary) == data["binary"], "Binary digest mismatch")
    binary.chmod(0o700)
    info = inspect(binary)
    check(
        info == evidence
        and info["commit"] == data["commit"]
        and info["previousCommit"] == data["previous"]
        and (mode == "exact" or portable_web(info))
        and info["schemaVersion"] == data["schema"]
        and info.get("version") == data["version"],
        "Embedded release identity mismatch",
    )
    return binary, data["commit"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    sign(args.directory, args.key, args.version)
