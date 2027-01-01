"""Audit the public rc.1 npm lock in a non-root, read-only, network-none Linux builder.

Use --lockfile FILE --cache DIR [--cache DIR ...]. Every lock entry is checked,
including optional packages for other platforms. --scope linux-x64 restricts
the completeness requirement only. Exit 0 means the requested scope is covered,
1 means missing bytes, 2 means invalid input, corruption or a failed import.

To prepare a fresh cache add --tarballs DIR --output-cache NEW_DIR. Only local
.tgz files matching locked SHA-512 digests are accepted. Keep the destination
under private TMPDIR. Use npm ci --offline --ignore-scripts --no-audit --no-fund
--cache NEW_DIR in a separate disposable copy of the original frontend.
"""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

# frontend/package-lock.json from 91a7096a5f8d24a3277621ad53b84c1f2bfaa533.
RC1_LOCK = "a6cd4424da26c72d92ed1c5eaf3c813a0ae6f959623735d5932f497c989e096b"
CONTENT = Path("_cacache/content-v2/sha512")
NAME = r"(?:@[a-z0-9._-]+/)?[a-z0-9._-]+"


class Invalid(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Invalid(message)


def directory(path):
    path = path.absolute()
    require(path.resolve(strict=True) == path and path.is_dir(), "Expected a directory without links")
    return path


def scratch_root():
    require(
        os.geteuid() != 0
        and os.listdir("/sys/class/net") == ["lo"]
        and os.statvfs("/").f_flag & os.ST_RDONLY,
        "Use a non-root, network-none builder with a read-only root",
    )
    require(os.environ.get("TMPDIR"), "Provide a private TMPDIR")
    path = directory(Path(os.environ["TMPDIR"]))
    info = path.stat()
    require(
        not path.is_relative_to("/tmp") and info.st_uid == os.geteuid() and not info.st_mode & 0o077,
        "Expected private scratch",
    )
    return path


def read_file(path, limit=64 << 20):
    path = path.absolute()
    require(path.resolve(strict=True) == path, "Unexpected input link")
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_size <= limit, "Invalid or oversized input")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        require(os.path.samestat(info, os.fstat(stream.fileno())), "Input replaced")
        data = stream.read(limit + 1)
    require(len(data) == info.st_size, "Input changed")
    return data


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Duplicate lock key")
    return obj


def integrity(data):
    return "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")


def digest_hex(sri):
    raw = base64.b64decode(sri.removeprefix("sha512-"), validate=True)
    require(
        len(raw) == 64 and sri == "sha512-" + base64.b64encode(raw).decode("ascii"),
        "Expected a single canonical SHA-512 integrity value",
    )
    return raw.hex()


def blob_path(cache, sri):
    h = digest_hex(sri)
    return cache / CONTENT / h[:2] / h[2:4] / h[4:]


def supports(values, target):
    require(isinstance(values, list) and all(isinstance(v, str) for v in values), "Invalid platform filter")
    return "!" + target not in values and (all(v.startswith("!") for v in values) or target in values)


def locked_bytes(path, expected):
    data = read_file(path, 4 << 20)
    require(hashlib.sha256(data).hexdigest() == expected, "Unexpected predecessor lock SHA-256")
    return data


def read_lock(path, expected):
    lock = json.loads(locked_bytes(path, expected), object_pairs_hook=unique)
    require(lock["lockfileVersion"] == 3 and "" in lock["packages"], "Expected npm lock v3")
    packages = []
    for location, item in sorted(lock["packages"].items()):
        if not location:
            continue
        require(
            re.fullmatch(rf"(?:node_modules/{NAME}/)*node_modules/{NAME}", location), "Invalid package path"
        )
        name = location.rsplit("node_modules/", 1)[1]
        version = item["version"]
        require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[\w.-]+)?", version, re.ASCII), "Invalid version")
        url = f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz"
        require(item["resolved"] == url and not item.get("link"), "Unexpected package source")
        sri = item["integrity"]
        digest_hex(sri)
        packages.append(
            {
                "location": location,
                "name": name,
                "version": version,
                "resolved": url,
                "integrity": sri,
                "linuxX64": supports(item.get("os", []), "linux") and supports(item.get("cpu", []), "x64"),
            }
        )
    require(packages, "Empty package lock")
    return packages


def scan(packages, caches):
    sources, corrupt = {}, []
    for package in packages:
        sri = package["integrity"]
        for index, cache in enumerate(caches):
            path = blob_path(cache, sri)
            require(path.resolve() == path, "Unexpected cache link")
            try:
                value = integrity(read_file(path))
            except FileNotFoundError:
                continue
            if value == sri:
                sources.setdefault(sri, path)
            else:
                corrupt.append({**package, "cacheIndex": index, "actualIntegrity": value})
    return sources, corrupt


def supplied(packages, folder):
    allowed = {p["integrity"] for p in packages}
    files = {}
    for path in sorted(folder.iterdir()):
        require(path.suffix == ".tgz", "Supply a flat directory containing only .tgz files")
        sri = integrity(read_file(path))
        require(sri in allowed, "Tarball does not match any locked SHA-512")
        require(sri not in files, "Duplicate tarball")
        files[sri] = path
    require(files, "No tarballs supplied")
    return files


def cache_add(work, cache, files):
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(work),
        "TMPDIR": str(work),
        "TEMP": str(work),
        "TMP": str(work),
        "XDG_CACHE_HOME": str(work / "xdg"),
        "XDG_CONFIG_HOME": str(work / "config"),
        "npm_config_userconfig": str(work / "empty-user"),
        "npm_config_globalconfig": str(work / "empty-global"),
        "npm_config_update_notifier": "false",
        "npm_config_offline": "true",
    }
    subprocess.run(
        [
            "npm",
            "cache",
            "add",
            "--offline",
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
            "--cache",
            cache,
            "--",
            *files,
        ],
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=120,
        check=True,
    )


def prepare(root, output, sources, lockfile, expected):
    # npm sees only private snapshots with generated names. Recheck the input
    # bytes before passing anything to npm, then re-read every resulting blob.
    with tempfile.TemporaryDirectory(dir=root, prefix="npm-baseline-") as tmp:
        work = Path(tmp)
        cache = work / "cache"
        files = []
        for number, (sri, source) in enumerate(sources.items()):
            data = read_file(source)
            require(integrity(data) == sri, "Package changed before import")
            path = work / f"{number}.tgz"
            path.write_bytes(data)
            files.append(path)
        locked_bytes(lockfile, expected)
        cache_add(work, cache, files)
        published = work / "verified"
        for sri in sources:
            source = blob_path(cache, sri)
            require(integrity(read_file(source)) == sri, "npm cache verification failed")
            target = blob_path(published, sri)
            target.parent.mkdir(parents=True, exist_ok=True)
            source.rename(target)
        # The final directory is exclusively created. Publish the verified
        # content tree only, leaving npm logs and local path indexes behind.
        locked_bytes(lockfile, expected)
        output.mkdir(mode=0o700)
        try:
            (published / "_cacache").rename(output / "_cacache")
        except OSError:
            output.rmdir()
            raise


def summary(packages, sources):
    count = sum(p["integrity"] in sources for p in packages)
    return {"total": len(packages), "verified": count, "missing": len(packages) - count}


def audit(args, root, expected):
    packages = read_lock(args.lockfile, expected)
    caches = [directory(path) for path in args.cache]
    output = args.output_cache
    if output:
        folder = directory(args.tarballs)
        output = output.absolute()
        directory(output.parent)
        require(
            output.is_relative_to(root)
            and not output.exists()
            and not output.is_symlink()
            and not any(output.is_relative_to(p) for p in [folder, *caches]),
            "Use a new, independent cache directory under TMPDIR",
        )
    sources, corrupt = scan(packages, caches)
    extra = supplied(packages, folder) if output else {}
    sources.update(extra)
    linux = [p for p in packages if p["linuxX64"]]
    missing = [p for p in packages if p["integrity"] not in sources]
    ready = not corrupt and not any(args.scope == "all" or p["linuxX64"] for p in missing)
    if output and ready:
        prepare(root, output, sources, args.lockfile, expected)
    return {
        "lockSha256": expected,
        "scope": args.scope,
        "scopeReady": ready,
        "all": summary(packages, sources),
        "linuxX64": summary(linux, sources),
        "missing": missing,
        "corrupt": corrupt,
        "suppliedTarballs": len(extra),
        "cacheCreated": bool(output and ready),
    }


def main(argv=None, *, expected=RC1_LOCK):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--lockfile", type=Path, required=True)
    parser.add_argument("--cache", type=Path, action="append", required=True, help="Read-only npm cache root")
    parser.add_argument("--scope", choices=("all", "linux-x64"), default="all")
    parser.add_argument("--tarballs", type=Path, help="Directory of already downloaded .tgz files")
    parser.add_argument("--output-cache", type=Path)
    args = parser.parse_args(argv)
    if bool(args.tarballs) != bool(args.output_cache):
        parser.error("--tarballs and --output-cache must be supplied together")
    os.umask(0o077)
    try:
        report = audit(args, scratch_root(), expected)
    except Invalid as error:
        print(error, file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
        print("Cannot validate the lock, inputs or offline npm cache", file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True))
    if report["corrupt"]:
        return 2
    return 0 if report["scopeReady"] else 1


if __name__ == "__main__":
    sys.exit(main())
