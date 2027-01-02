"""Assemble or recheck a private Rust Linux x64 candidate inside the offline builder."""

import argparse
from configparser import ConfigParser, Error as ConfigError
from contextlib import contextmanager
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import sys
import subprocess
import tarfile
import tempfile
import tomllib
import zlib

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "codex-rc-rust-candidate.tar.gz"
OUTER = ARCHIVE + ".sha256"
INPUTS = ("codex-rc", "package-info.json", "build-evidence.json")
REPORTS = ("component-inventory.json", "notice-review.json")
MEMBERS = (*INPUTS, *REPORTS, "README.md", "rust-rc.toml.example", "rust-rc.service", "SHA256SUMS")
COMMIT = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")
FINGERPRINT = re.compile(
    r"assets/[\w-]+(?:\.[\w-]+)*-[\w-]{8,}\.(?:js|css|ttf|woff2?|png|svg|webp|ico)", re.ASCII
)
LICENSE_SHA = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"


class Rejected(ValueError):
    """A short diagnostic safe to print without disclosing paths or process output."""


def require(ok, message):
    if not ok:
        raise Rejected(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Duplicate JSON key")
    return obj


def document(data):
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    require(isinstance(obj, dict), "Expected a JSON object")
    return obj


def directory(path):
    require(path.absolute() == path.resolve(strict=True) and path.is_dir(), "Expected real directory")
    return path.absolute()


@contextmanager
def regular(path):
    directory(path.parent)
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode), "Expected regular input")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        require(os.path.samestat(info, os.fstat(stream.fileno())), "Input replaced")
        yield stream


def read(path, limit=16 << 20):
    with regular(path) as stream:
        data = stream.read(limit + 1)
    require(0 < len(data) <= limit, "Empty or oversized input")
    return data


def digest(path):
    with regular(path) as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def offline():
    # Only a freshly built, local candidate in the network-none test namespace.
    require(os.geteuid() != 0 and os.listdir("/sys/class/net") == ["lo"], "Expected offline non-root builder")
    scratch = directory(Path(os.environ["TMPDIR"]))
    require(not scratch.is_relative_to("/tmp"), "Expected private scratch")
    return scratch


def package_info(binary, *, development=False):
    with tempfile.TemporaryDirectory(dir=offline()) as temp:
        env = {key: temp for key in ("HOME", "TMP", "TEMP", "TMPDIR", "SQLITE_TMPDIR", "XDG_CACHE_HOME")}
        result = subprocess.run(
            [binary.absolute(), "--package-info"],
            cwd=temp,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=15,
        )
    if (
        development
        and result.returncode == 1
        and result.stderr.strip() == b"Error: No embedded release manifest"
    ):
        require(not result.stdout, "Unexpected development report")
        return None
    require(result.returncode == 0 and not result.stderr, "Candidate package-info failed")
    require(len(result.stdout) <= 65536, "Oversized package-info")
    return result.stdout


def workbench(dist):
    def fail(error):
        raise error

    dist = directory(dist)
    files = {}
    for base, children, entries in os.walk(dist, onerror=fail, followlinks=False):
        for child in children:
            directory(Path(base) / child)
        for entry in entries:
            path = Path(base) / entry
            name = path.relative_to(dist).as_posix()
            require(
                re.fullmatch(r"(?:[\w-]+/)*[\w-]+(?:\.[\w-]+)*", name, re.ASCII),
                "Invalid workbench path",
            )
            files[name] = read(path)
    require({"index.html", "sw.js"} <= files.keys(), "Missing application shell")
    imports = set(re.findall(rb'(?:src|href)="(/assets/[^"\s]+)"', files["index.html"]))
    require(imports and all(item[1:].decode() in files for item in imports), "Missing entry asset")
    return files


def web_digest(hashes):
    total = hashlib.sha256()
    for name, value in sorted(hashes.items()):
        total.update(name.encode() + b"\0" + bytes.fromhex(value))
    return total.hexdigest()


def clean_index(index, commit):
    """Undo exactly the one insertion made by prepare-portable-release.mjs."""
    marker = f'<meta name="codex-rc-build" content="{commit}">\n</head>'.encode("ascii")
    require(
        index.count(marker) == 1
        and index.lower().count(b"codex-rc-build") == 1
        and index.count(b"</head>") == 1,
        "Invalid build marker",
    )
    return index.replace(marker, b"</head>")


def retained(files, commit, *, history=None):
    """Bind both retained and shared names to the source manifest and actual bytes."""
    if "portable-release.json" not in files:
        require(b"codex-rc-build" not in files["index.html"].lower(), "Build marker without manifest")
        return {}, None
    manifest = document(files["portable-release.json"])
    previous = manifest["previousCommit"]
    require(
        type(manifest["format"]) is int
        and manifest["format"] == 1
        and isinstance(commit, str)
        and COMMIT.fullmatch(commit)
        and manifest["commit"] == commit
        and COMMIT.fullmatch(previous)
        and previous != commit
        and SHA256.fullmatch(manifest["previousIndexSha256"])
        and manifest["currentIndexSha256"] == sha(files["index.html"]),
        "Stale retention manifest",
    )
    clean_index(files["index.html"], commit)
    origins = {}
    for group in ("shared", "retained"):
        require(isinstance(manifest[group], list), "Invalid previous asset group")
        for row in manifest[group]:
            name = "assets/" + row["name"]
            require(
                FINGERPRINT.fullmatch(name)
                and name not in origins
                and name in files
                and type(row["bytes"]) is int
                and row["bytes"] == len(files[name])
                and row["sha256"] == sha(files[name]),
                "Invalid previous asset",
            )
            origins[name] = group
    require(origins, "Missing previous assets")
    current = {name for name in files if FINGERPRINT.fullmatch(name) and origins.get(name) != "retained"}
    if history is None:
        history = (
            [] if current == origins.keys() else [sorted(name.removeprefix("assets/") for name in origins)]
        )
    else:
        from rust_retained_history import generations

        require([list(g) for g in generations(files, commit)] == history, "Wrong historical sources")
    require(manifest["assetHistory"] == history, "Unexpected retained history")
    return origins, manifest


def check_package(info, commit, hashes):
    require(
        COMMIT.fullmatch(commit)
        and info["commit"] == info["rustCommit"] == info["webCommit"] == commit
        and info["os"] == "linux"
        and info["arch"] == "x86_64"
        and info["buildProfile"] in {"package", "update", "build"}
        and info["apiVersion"] == 2
        and info["coreSessionsOnly"] is True
        and info["frontendSha256"] == web_digest(hashes)
        and info["frontendFiles"] == len(hashes)
        and SHA256.fullmatch(info["exampleSha256"])
        and SHA256.fullmatch(info["updateKeySha256"])
        and re.fullmatch(r"\d+\.\d+\.\d+(?:\.\d+)?", info["sqliteVersion"]),
        "Unexpected Linux package or mismatched workbench",
    )


def check_sources(info, root):
    rust = tomllib.loads(read(root / "rust/Cargo.toml").decode())["package"]
    frontend = document(read(root / "frontend/package.json"))
    schema = re.findall(rb"^PRAGMA user_version=(\d+);", read(root / "rust/src/schema.sql"), re.M)
    require(
        info["version"] == rust["version"]
        and info["webVersion"] == frontend["version"]
        and schema == [str(info["schemaVersion"]).encode()]
        and info["updateKeySha256"] == digest(root / "scripts/github-release.pub"),
        "Source metadata differs from the candidate",
    )


def check_template(raw):
    settings = tomllib.loads(raw.decode())
    require(
        settings
        == {
            "config_dir": "~/.codex-rc-rust-test",
            "port": 6202,
            "remember_days": 30,
            "public_registration": False,
            "ssh_direct_only": True,
        }
        and settings["public_registration"] is False
        and settings["ssh_direct_only"] is True,
        "Expected the public Rust loopback template",
    )


def check_service(raw):
    unit = ConfigParser(interpolation=None, delimiters=("=",))
    unit.optionxform = str
    unit.read_string(raw.decode())
    require(
        not unit.defaults()
        and set(unit.sections()) == {"Unit", "Service", "Install"}
        and dict(unit["Unit"])
        == {
            "Description": "Codex RC (private Rust Linux candidate)",
            "After": "network-online.target",
        }
        and dict(unit["Service"])
        == {
            "Type": "simple",
            "ExecStart": "%h/.local/bin/codex-rc-rust -c %h/.config/codex-rc-rust/rust-rc.toml"
            " --data-dir %h/.codex-rc-rust-test",
            "Restart": "on-failure",
            "RestartSec": "5s",
            "UMask": "0077",
            "NoNewPrivileges": "yes",
        }
        and dict(unit["Install"]) == {"WantedBy": "default.target"},
        "Unexpected Rust user service",
    )


def check_sums(data, expected):
    seen = {}
    for line in data.decode("ascii").splitlines():
        value, _, name = line.partition("  ")
        require(name not in seen and SHA256.fullmatch(value), "Invalid checksum row")
        seen[name] = value
    require(set(seen) in (set(INPUTS), set(INPUTS + REPORTS)), "Incomplete candidate checksum list")
    require(all(expected[name] == value for name, value in seen.items()), "Candidate checksum mismatch")


def check_notices(inventory, review):
    components = review["components"]
    texts = review["textsBySha256"]
    require(
        review["missingTexts"] == []
        and components
        and texts
        and all(text.strip() and sha(text.encode()) == key for key, text in texts.items())
        and all(refs and refs.keys() <= texts.keys() for refs in components.values())
        and review["standardLicenseSources"].keys() <= components.keys(),
        "Missing or modified notice",
    )
    native = inventory["native"]
    require(native["builderPackages"] and inventory["rust"]["packages"], "Missing native components")
    expected = {native["rustc"], "sqlite@" + native["sqlite"]["VERSION"]}
    for name, version in native["builderPackages"].items():
        expected.add(f"builder/{name}@{version}")
    for key, crate in inventory["rust"]["packages"].items():
        suffix = "-" + crate["version"]
        require(key.endswith(suffix), "Inconsistent crate version")
        expected.add("rust/" + key.removesuffix(suffix) + "@" + crate["version"])
    for tag, web in inventory["frontend"].items():
        require(
            web["packages"] and all(label.startswith(tag + "/node_modules/") for label in web["packages"]),
            "Invalid frontend components",
        )
        expected.update(web["packages"])
    require(expected == components.keys(), "Inventory and notice components disagree")


def history_from_reports(evidence, inventory, review):
    """History is optional only for the original two-source package layout."""
    if "previousEvidenceSha256" not in evidence:
        require(
            all(k not in inventory for k in ("historySources", "assetHistory", "previousIndexSha256")),
            "Unexpected historical sources",
        )
        return None
    require(
        evidence["profile"] == "update"
        and SHA256.fullmatch(evidence["previousEvidenceSha256"])
        and SHA256.fullmatch(evidence["previousPackageInfoSha256"])
        and SHA256.fullmatch(inventory["previousIndexSha256"]),
        "Missing authenticated predecessor evidence",
    )
    # Both reports are part of the same signed archive. Each historical
    # generation retained by the stock packager needs a real audited source.
    generations = inventory["assetHistory"]
    origins = inventory["historySources"]
    require(
        isinstance(generations, list) and isinstance(origins, list) and len(generations) == len(origins) <= 3,
        "Missing history identities",
    )
    expected = {"current", "previous"}
    commits = {inventory["commit"]}
    for index, item in enumerate(origins):
        tag, source = item["tag"], item["commit"]
        require(
            set(item) == {"tag", "commit"}
            and COMMIT.fullmatch(source)
            and source not in commits
            and (
                (tag == "previous" and index == 0 and source == inventory["previousCommit"])
                or (tag == f"history{len(expected) - 1}" and source != inventory["previousCommit"])
            ),
            "Unidentified historical frontend",
        )
        expected.add(tag)
        commits.add(source)
    require(inventory["frontend"].keys() == expected, "Unaudited frontend source")
    require(review["previousCommit"] == inventory["previousCommit"], "Unexpected prior review")
    # The packager elides the immediate generation only when the old and
    # current immutable file sets coincide. In that case all active files
    # are shared, even if older, different generations remain.
    declared = inventory["previousAssets"]
    active = {
        name.removeprefix("assets/")
        for name in inventory["embedded"]
        if FINGERPRINT.fullmatch(name) and declared.get(name) != "retained"
    }
    previous = set(generations[0]) if origins and origins[0]["tag"] == "previous" else active
    shared = {name.removeprefix("assets/") for name, group in declared.items() if group == "shared"}
    require(shared == active.intersection(previous), "Shared set differs from immediate predecessor")
    return generations


def checked_history(data):
    evidence = document(data["build-evidence.json"])
    inventory, review = (document(data[name]) for name in REPORTS)
    for field, name in zip(("componentInventorySha256", "noticeReviewSha256"), REPORTS, strict=True):
        if "previousEvidenceSha256" in evidence or field in evidence:
            require(evidence.get(field) == sha(data[name]), "Unbound history reports")
    return history_from_reports(evidence, inventory, review)


def check_reports(data, info, binary_sha, size, hashes, origins, previous, root):
    evidence, inventory, review = (document(data[name]) for name in ("build-evidence.json", *REPORTS))
    commit = info["commit"]
    require(
        evidence["sourceCommit"] == commit
        and evidence["profile"] == info["buildProfile"]
        and evidence["binarySha256"] == binary_sha
        and evidence["packageInfoSha256"] == sha(data["package-info.json"])
        and evidence.get("trackedSourceModified", False) is False,
        "Build evidence mismatch",
    )
    if evidence["profile"] == "update":
        require(
            COMMIT.fullmatch(evidence["previousCommit"])
            and evidence["previousCommit"] != commit
            and SHA256.fullmatch(evidence["previousBinarySha256"]),
            "Invalid update predecessor",
        )
    for report in (inventory, review):
        require(
            report["packageSha256"] == binary_sha
            and report["commit"] == commit
            and report["previousCommit"] == inventory["previousCommit"]
            and report["requiresManualReview"] is True,
            "Report identity mismatch",
        )
    history = checked_history(data)
    previous_commit = inventory["previousCommit"]
    if previous_commit is not None:
        require(
            COMMIT.fullmatch(previous_commit)
            and previous_commit != commit
            and evidence.get("previousCommit", previous_commit) == previous_commit
            and (history is not None or inventory["frontend"].keys() == {"current", "previous"}),
            "Missing prior source evidence",
        )
    else:
        require(inventory["frontend"].keys() == {"current"}, "Unidentified prior source")
    if evidence["profile"] == "package" and previous_commit is not None:
        prior = inventory["frontend"]["previous"]
        proof = evidence["webBaseline"]
        require(
            "previousBinarySha256" not in evidence
            and "previousCommit" not in evidence
            and proof["currentCommit"] == commit
            and proof["previousWebCommit"] == previous_commit
            and proof["indexSha256"] == prior["indexSha256"]
            and proof["lockSha256"] == prior["lockSha256"]
            and proof["webVersion"] == prior["version"]
            and SHA256.fullmatch(proof["webSourceSha256"])
            and SHA256.fullmatch(proof["archiveSha256"])
            and SHA256.fullmatch(proof["frontendSha256"]),
            "Web baseline evidence mismatch",
        )
    else:
        require("webBaseline" not in evidence, "Unexpected Web baseline evidence")
    if previous is not None:
        require(
            previous["previousCommit"] == previous_commit
            and previous["previousIndexSha256"]
            == (
                inventory["previousIndexSha256"]
                if history is not None
                else inventory["frontend"]["previous"]["indexSha256"]
            )
            and inventory["previousAssets"] == origins,
            "Stale retention",
        )
    else:
        require(history is None, "Historical sources without a release manifest")
        shared = {key: "shared" for key in hashes if previous_commit and FINGERPRINT.fullmatch(key)}
        require(
            inventory["previousAssets"] == shared,
            "Unaccounted retained asset",
        )
    rust = inventory["rust"]
    web = inventory["frontend"]["current"]
    require(
        inventory["packageBytes"] == size
        and inventory["embedded"] == hashes
        and inventory["native"]["sqlite"]["VERSION"] == info["sqliteVersion"]
        and rust["target"] == "x86_64-unknown-linux-gnu"
        and rust["version"] == info["version"]
        and rust["lockSha256"] == digest(root / "rust/Cargo.lock")
        and web["version"] == info["webVersion"]
        and web["lockSha256"] == digest(root / "frontend/package-lock.json")
        and web["indexSha256"] == hashes["index.html"],
        "Invalid component inventory",
    )
    for key, suffix in (("webCode", (".css", ".js")), ("fonts", ".woff2"), ("notices", "-license.txt")):
        require(
            inventory[key] == {name: value for name, value in hashes.items() if name.endswith(suffix)},
            "Component files differ from workbench",
        )
    check_notices(inventory, review)


def release_guide(root, commit):
    license_text = read(root / "LICENSE")
    require(sha(license_text) == LICENSE_SHA, "Expected complete project GPLv3 text")
    source = f"https://github.com/wanguo99/codex-rc/archive/{commit}.tar.gz"
    return (
        read(root / "docs/rust-rc-linux.md")
        + (
            "\n## 项目许可和源码\n\nCopyright (C) 2026 guohao\n\n"
            "codex-rc 自有代码和文档采用 GPL-3.0-only（仅第 3 版），不提供担保。"
            "第三方组件各自的许可见随包复核文件。\n\n"
            f"[对应提交的项目源码]({source})。私有提交可能尚未公开，离线移交时请同时核对源码。\n\n"
            "~~~text\n"
        ).encode()
        + license_text
        + b"~~~\n"
    )


def inputs(candidate, stage, root, commit, dist):
    candidate = directory(candidate)
    binary = stage / "codex-rc"
    with regular(candidate / binary.name) as source, binary.open("xb") as target:
        require(os.fstat(source.fileno()).st_mode & 0o111, "Candidate is not executable")
        header = source.read(64)
        require(
            len(header) == 64
            and header[:7] == b"\x7fELF\x02\x01\x01"
            and struct.unpack_from("<HH", header, 16) == (3, 62),
            "Expected Linux x64 PIE",
        )
        target.write(header)
        shutil.copyfileobj(source, target)
    binary.chmod(0o500)
    binary_sha = digest(binary)
    data = {name: read(candidate / name, 64 << 20) for name in (*INPUTS[1:], *REPORTS)}
    checks = {binary.name: binary_sha, **{name: sha(body) for name, body in data.items()}}
    check_sums(read(candidate / "SHA256SUMS", 4096), checks)
    info = document(data["package-info.json"])
    files = workbench(dist)
    hashes = {name: sha(body) for name, body in files.items()}
    check_package(info, commit, hashes)
    check_sources(info, root)
    origins, previous = retained(files, commit, history=checked_history(data))
    check_reports(data, info, binary_sha, binary.stat().st_size, hashes, origins, previous, root)
    template = read(root / "examples/rust-rc.toml")
    require(sha(template) == info["exampleSha256"], "Configuration differs from embedded example")
    check_template(template)
    data["rust-rc.toml.example"] = template
    data["rust-rc.service"] = read(root / "examples/rust-rc.service")
    check_service(data["rust-rc.service"])
    data["README.md"] = release_guide(root, commit)

    # Only the isolated copy runs, after its architecture and recorded hashes agree.
    require(package_info(binary) == data["package-info.json"], "Executable report mismatch")
    require(digest(binary) == binary_sha, "Executable changed during verification")
    checks.update({name: sha(body) for name, body in data.items()})
    data["SHA256SUMS"] = "".join(f"{checks[name]}  {name}\n" for name in MEMBERS[:-1]).encode("ascii")
    checks["SHA256SUMS"] = sha(data["SHA256SUMS"])
    return binary, data, checks


def members(binary, data):
    for name in MEMBERS:
        member = tarfile.TarInfo(name)
        member.uname = member.gname = "root"
        member.mode = 0o755 if name == binary.name else 0o644
        member.size = binary.stat().st_size if name == binary.name else len(data[name])
        yield member


def write_archive(stage, binary, data):
    archive = stage / ARCHIVE
    with (
        archive.open("xb") as output,
        gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as compressed,
        tarfile.open(mode="w|", fileobj=compressed, format=tarfile.USTAR_FORMAT) as bundle,
    ):
        for member in members(binary, data):
            if member.name == binary.name:
                with regular(binary) as body:
                    bundle.addfile(member, body)
            else:
                bundle.addfile(member, io.BytesIO(data[member.name]))
    archive.chmod(0o600)
    with (stage / OUTER).open("x", encoding="ascii") as stream:
        stream.write(f"{digest(archive)}  {ARCHIVE}\n")
    (stage / OUTER).chmod(0o600)


def verify(output, binary, data, checks):
    archive = output / ARCHIVE
    # Compare canonical USTAR headers, not paths or sizes supplied by an archive.
    # Also consume the end markers and gzip trailer to detect truncated or appended payloads.
    with regular(archive) as source, gzip.GzipFile(fileobj=source, mode="rb") as stream:
        outer = hashlib.file_digest(source, "sha256").hexdigest()
        require(read(output / OUTER, 256) == f"{outer}  {ARCHIVE}\n".encode(), "Archive digest mismatch")
        source.seek(0)
        for member in members(binary, data):
            require(
                stream.read(tarfile.BLOCKSIZE) == member.tobuf(tarfile.USTAR_FORMAT),
                "Invalid archive member",
            )
            value = hashlib.sha256()
            remaining = member.size
            while remaining:
                chunk = stream.read(min(remaining, 1 << 20))
                require(chunk, "Truncated archive member")
                value.update(chunk)
                remaining -= len(chunk)
            require(value.hexdigest() == checks[member.name], "Changed archive bytes")
            padding = -member.size % tarfile.BLOCKSIZE
            require(stream.read(padding) == bytes(padding), "Invalid member padding")
        tail = 2 * tarfile.BLOCKSIZE
        tail += -(stream.tell() + tail) % tarfile.RECORDSIZE
        require(stream.read(tail + 1) == bytes(tail), "Unexpected archive members")


def publish(stage, output):
    # Hard links provide no-replace publication on the same filesystem, including
    # when a competing writer creates a path after the initial existence checks.
    os.link(stage / ARCHIVE, output / ARCHIVE)
    try:
        os.link(stage / OUTER, output / OUTER)
    except OSError:
        if os.path.samestat((stage / ARCHIVE).lstat(), (output / ARCHIVE).lstat()):
            (output / ARCHIVE).unlink()
        raise


def assemble(candidate, output, commit, dist, *, root=ROOT, verify_only=False):
    scratch = offline()
    require(COMMIT.fullmatch(commit), "Expected full source commit")
    require(
        output.absolute() == output.resolve() and not output.resolve().is_relative_to("/tmp"),
        "Invalid output",
    )
    if not verify_only and any(os.path.lexists(output / name) for name in (ARCHIVE, OUTER)):
        raise FileExistsError("Refusing to replace an archive or digest")
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        binary, data, checks = inputs(candidate, Path(tmp), root, commit, dist)
        if verify_only:
            verify(directory(output), binary, data, checks)
            return
        output.mkdir(mode=0o700, parents=True, exist_ok=True)
        output = directory(output)
        with tempfile.TemporaryDirectory(dir=output, prefix=".rust-candidate-") as staging:
            stage = Path(staging)
            write_archive(stage, binary, data)
            verify(stage, binary, data, checks)
            publish(stage, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--commit", required=True)
    parser.add_argument("--dist", type=Path, default=ROOT / "frontend/dist")
    parser.add_argument(
        "--verify", action="store_true", help="Recheck an existing archive without publishing"
    )
    args = parser.parse_args()
    try:
        assemble(
            args.candidate, args.output or args.candidate, args.commit, args.dist, verify_only=args.verify
        )
    except Rejected as exc:
        parser.exit(1, f"Linux candidate rejected. {exc}\n")
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        EOFError,
        ConfigError,
        tarfile.TarError,
        zlib.error,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(1, f"Linux candidate rejected ({type(exc).__name__}).\n")
    print(f"Verified {ARCHIVE}, {len(MEMBERS)} regular files, private candidate only.")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    main()
