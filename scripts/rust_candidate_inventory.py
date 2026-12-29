"""Audit a Linux x64 Rust candidate in the pinned offline builder, without running it.

Run from the exported source root after installation into a private output directory.
python -B scripts/rust_candidate_inventory.py BINARY OUTPUT --commit COMMIT --sha256 DIGEST
For a staged upgrade also pass --previous-frontend ROOT --previous-commit COMMIT.
For a fresh build, --cargo-messages accepts the stdout of the release build with
--message-format=json-render-diagnostics. Keep this private build log outside OUTPUT.
"""

import argparse
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tomllib

from rust_candidate_assets import NOTICE, Notices, digest, frontend, provenance, read, require

TARGET = "x86_64-unknown-linux-gnu"
REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"
VENDOR = Path("/opt/rust-vendor")
# These precise published archives declare Apache-2.0 but omit the standalone
# text. Record the substitution for review. Never silently apply it to new crates.
STANDARD_APACHE = {
    "asn1-rs-impl-0.2.0": "7b18050c2cd6fe86c3a76584ef5e0baf286d038cda203eb6223df2cc413565f7",
    "delegate-0.13.5": "780eb241654bf097afb00fc5f054a09b687dad862e485fdcf8399bb056565370",
    "russh-0.67.1": "40833aaf5f9a97e05238fc541e7439389c61588b5b9249bc74bf93e13821b50f",
    "russh-cryptovec-0.66.2": "d5f36f9894959e0e6a49b09c20acbb77edcf651d34640925c934bd21ff1b13d6",
    "russh-util-0.66.0": "39f57502a1b07a682f5591d8b3d89cccbd88c7d0984cc777d5f12295cad55603",
}


def sections(binary):
    """Read ELF64 PIE section addresses and file contents, never dlopen the input."""
    require(
        len(binary) >= 64
        and binary[:7] == b"\x7fELF\x02\x01\x01"
        and struct.unpack_from("<HH", binary, 16) == (3, 62),
        "Expected Linux x64 PIE candidate",
    )
    offset = struct.unpack_from("<Q", binary, 40)[0]
    size, count, names = struct.unpack_from("<HHH", binary, 58)
    require(size == 64 and names < count and offset + count * size == len(binary), "Unexpected ELF layout")
    headers = list(struct.iter_unpack("<IIQQQQIIQQ", binary[offset:]))

    def content(header):
        start, length = header[4:6]
        require(start + length <= len(binary), "Truncated ELF section")
        return binary[start : start + length]

    strings = content(headers[names])
    result = {}
    for header in headers[1:]:
        if header[1] == 8:  # SHT_NOBITS
            continue
        name = strings[header[0] : strings.index(b"\0", header[0])].decode("ascii")
        require(name not in result, "Duplicate ELF section")
        result[name] = (header[3], content(header))
    required = {".text", ".comment", ".rodata", ".data.rel.ro", ".rela.dyn", ".dynamic", ".dynstr"}
    require(required <= result.keys(), "Unexpected Rust executable layout")
    return result


def embedded(elf):
    """Decode rust-embed 8.14's sorted ENTRIES, including both relocated slices.

    The pinned x64 compiler emits 104-byte rows with the path at 0, deterministic
    timestamps at 16, SHA-256 at 48 and borrowed data at 88. Fail on layout drift.
    """
    base, rows = elf[".data.rel.ro"]
    address, data = elf[".rodata"]
    pointers = {
        dest - base: target - address
        for dest, kind, target in struct.iter_unpack("<QQq", elf[".rela.dyn"][1])
        if kind == 8 and base <= dest < base + len(rows)  # R_X86_64_RELATIVE
    }

    def payload(slot):
        start = pointers.get(slot, -1)
        length = struct.unpack_from("<Q", rows, slot + 8)[0]
        require(0 <= start < start + length <= len(data), "Invalid embedded slice")
        return data[start : start + length]

    result = {}
    previous = None
    for pos in sorted(pointers):
        if rows[pos + 16 : pos + 48] != struct.pack("<QQQQ", 1, 0, 1, 0):
            continue
        if rows[pos + 80 : pos + 88] != b"\xff" * 8:
            continue
        require(previous is None or pos == previous + 104, "Unexpected rust-embed table layout")
        previous = pos
        name = payload(pos).decode("utf-8")
        value = digest(payload(pos + 88))
        require(value == rows[pos + 48 : pos + 80].hex(), f"Changed embedded content {name}")
        require(name not in result, f"Duplicate embedded asset {name}")
        result[name] = value
    require(
        "index.html" in result and list(result) == sorted(result), "Missing or unordered rust-embed table"
    )
    return result


def cargo_tree(edges, root):
    output = subprocess.check_output(
        [
            "cargo",
            "tree",
            "--frozen",
            "--manifest-path",
            "rust/Cargo.toml",
            "--target",
            TARGET,
            "--edges",
            edges,
            "--prefix",
            "none",
        ],
        text=True,
    ).splitlines()
    require(output[0] == f"codex-rc v{root['version']} ({Path('rust').resolve()})", "Unexpected Cargo root")
    packages = set()
    for row in output[1:]:
        match = re.fullmatch(r"([\w-]+) v([\w.+-]+)(?: \(proc-macro\))?(?: \(\*\))?", row)
        require(match, "Non-registry or unexpected Cargo dependency")
        packages.add("-".join(match.groups()))
    return packages


def crate(folder, lock, notices):
    name, version = lock["name"], lock["version"]
    key = f"{name}-{version}"
    label = f"rust/{name}@{version}"
    require(folder.name == key and lock["source"] == REGISTRY, f"Unexpected Cargo source {key}")
    checksums = json.loads(read(folder / ".cargo-checksum.json"))
    require(checksums["package"] == lock["checksum"], f"Cargo checksum mismatch {key}")
    manifest = tomllib.loads(read(folder / "Cargo.toml").decode())["package"]
    require((manifest["name"], manifest["version"]) == (name, version), f"Cargo version mismatch {key}")
    license_id = manifest.get("license")
    require(isinstance(license_id, str) and license_id.strip(), f"Missing license declaration {key}")
    texts = {}
    require("Cargo.toml" in checksums["files"], f"Unverified manifest {key}")
    for file, expected in checksums["files"].items():
        require(not {"", ".", ".."}.intersection(file.split("/")), "Unexpected vendor path")
        body = read(folder / file)
        require(digest(body) == expected, f"Vendor checksum mismatch {key}/{file}")
        if (
            NOTICE.fullmatch(Path(file).name)
            or file.startswith("LICENSES/")
            or file == manifest.get("license-file")
        ):
            texts[file] = body
    if not texts and STANDARD_APACHE.get(key) == lock["checksum"]:
        require(license_id in {"Apache-2.0", "MIT OR Apache-2.0", "MIT/Apache-2.0"}, f"Changed terms {key}")
        path = Path("/usr/share/common-licenses/Apache-2.0")
        data = read(path)
        require(
            digest(data) == "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
            "Changed standard Apache text",
        )
        notices.substitutions[label] = str(path)
        texts[path.name] = data
    notices.add(label, texts)
    return {
        "version": version,
        "source": REGISTRY,
        "checksum": lock["checksum"],
        "license": license_id,
        "repository": manifest.get("repository"),
    }


def rust_inventory(rodata, notices):
    lock = read(Path("rust/Cargo.lock"))
    root = tomllib.loads(read(Path("rust/Cargo.toml")).decode())["package"]
    packages = {}
    for pkg in tomllib.loads(lock.decode())["package"]:
        if "source" not in pkg:
            require((pkg["name"], pkg["version"]) == ("codex-rc", root["version"]), "Wrong Cargo root")
            continue
        key = f"{pkg['name']}-{pkg['version']}"
        require(key not in packages and pkg["source"] == REGISTRY, f"Unknown Cargo source {key}")
        packages[key] = pkg
    normal = cargo_tree("normal,no-proc-macro", root)
    build = cargo_tree("normal,build", root)
    observed = {match.decode() for match in re.findall(rb"/opt/rust-vendor/([\w.+-]+)/", rodata)}
    require(
        observed and observed <= normal <= build <= packages.keys(),
        "ELF dependency outside locked Cargo tree",
    )
    components = {}
    for key in sorted(build):
        info = crate(VENDOR / key, packages[key], notices)
        info["scope"] = "normal" if key in normal else "build"
        # Optimisation removes paths. Only a subset has positive binary evidence.
        info["observedInElf"] = key in observed
        components[key] = info
    return {"version": root["version"], "lockSha256": digest(lock), "target": TARGET, "packages": components}


def compiler_artifacts(messages, rust, executable, expected_sha):
    """Tie a fresh compiler run to the installed file and the frozen Linux graph."""
    compiled = set()
    root = f"path+{Path('rust').resolve().as_uri()}#codex-rc@{rust['version']}"
    found_binary = finished = False
    for line in read(messages).splitlines():
        require(not finished, "Unexpected output after Cargo completion")
        item = json.loads(line)
        if item["reason"] == "build-finished":
            require(item["success"] is True, "Unsuccessful Cargo build")
            finished = True
        if item["reason"] != "compiler-artifact":
            continue
        if item["package_id"] == root:
            require(
                not found_binary
                and item["target"]["kind"] == ["bin"]
                and item["target"]["name"] == "codex-rc"
                and item["executable"] == str(executable)
                and digest(read(executable)) == expected_sha,
                "Cargo executable differs from candidate",
            )
            found_binary = True
        else:
            source, _, package = item["package_id"].partition("#")
            name, _, version = package.partition("@")
            require(source == REGISTRY and name and version, "Unexpected compiler input")
            compiled.add(f"{name}-{version}")
    require(finished and found_binary, "Incomplete Cargo build record")
    require(compiled == set(rust["packages"]), "Compiled crates differ from frozen dependency graph")
    return sorted(compiled)


def native_inventory(elf, rust, notices):
    compiler = subprocess.check_output(["rustc", "--version"], text=True).strip()
    require(
        compiler.replace("rustc ", "rustc version ").encode() in elf[".comment"][1], "Rust toolchain mismatch"
    )
    docs = Path("/opt/rust/share/doc/rust")
    notices.add(compiler, {"COPYRIGHT-library.html": read(docs / "COPYRIGHT-library.html")})

    strings = elf[".dynstr"][1]
    needed = sorted(
        strings[offset : strings.index(b"\0", offset)].decode("ascii")
        for tag, offset in struct.iter_unpack("<QQ", elf[".dynamic"][1])
        if tag == 1
    )
    require(
        needed == ["ld-linux-x86-64.so.2", "libc.so.6", "libgcc_s.so.1", "libm.so.6"],
        "Unexpected Linux shared library set",
    )
    system = {}
    for package in ("libc6", "libgcc-s1"):
        version = subprocess.check_output(["dpkg-query", "-W", package], text=True).split()[1]
        system[package] = version
        # Ubuntu's libgcc-s1 documentation points at gcc-12-base in the same image.
        copyright_file = (Path("/usr/share/doc") / package / "copyright").resolve(strict=True)
        require(copyright_file.is_relative_to("/usr/share/doc"), "Unexpected builder documentation path")
        notices.add(f"builder/{package}@{version}", {"copyright": read(copyright_file)})

    # SQLite is compiled from C inside libsqlite3-sys. Its upstream public-domain
    # dedication and source ID are separate from the Rust wrapper's MIT license.
    (sqlite,) = [key for key in rust["packages"] if key.startswith("libsqlite3-sys-")]
    header = read(VENDOR / sqlite / "sqlite3/sqlite3.h")
    identifiers = {}
    for field in ("VERSION", "SOURCE_ID"):
        match = re.search(rb"^#define SQLITE_" + field.encode() + rb'\s+"([^"]+)"', header, re.M)
        require(match and match[1] in elf[".rodata"][1], "Bundled SQLite source mismatch")
        identifiers[field] = match[1].decode()
    require(b"author disclaims copyright" in header[:512], "Missing SQLite notice")
    notices.add("sqlite@" + identifiers["VERSION"], {"sqlite3.h": header[: header.index(b"*" * 20, 10)]})
    return {"rustc": compiler, "needed": needed, "builderPackages": system, "sqlite": identifiers}


def inherited_inventory(
    current, prior, previous_commit, commit, history_sha, files, manifest, sources, notices
):
    """Repeat the pinned export comparison against the bytes actually embedded in the ELF."""
    import rust_linux_candidate as linux
    from rust_history_notices import inherit
    from rust_previous_export import load_previous
    from rust_retain_assets import clean_files
    from rust_retained_history import verify_staged

    work = prior.resolve().parents[1]
    require(prior.resolve() == work / "previous/frontend", "Wrong historical frontend path")
    previous = load_previous(work, previous_commit, history_sha)
    staged = linux.workbench(current / "dist")
    require({path: digest(raw) for path, raw in staged.items()} == files, "Staged release changed")
    receipt = linux.document(linux.read(work / "t/asset-budgets.json"))
    clean = clean_files(staged, commit, receipt, inherited=True)
    plan = verify_staged(previous.files, clean, staged, previous_commit, commit)
    require(manifest and not plan.reusable, "Missing marked update")
    return plan.origins, {
        "historySources": inherit(
            previous.inventory, previous.review, previous.manifest, plan, sources, notices
        ),
        "assetHistory": [list(group) for group in plan.history],
        "previousIndexSha256": manifest["previousIndexSha256"],
    }


def inspect(
    binary,
    commit,
    sha256,
    current,
    prior=None,
    previous_commit=None,
    cargo_messages=None,
    *,
    history_sha=None,
):
    require(re.fullmatch("[0-9a-f]{40}", commit), "Invalid source commit")
    require((prior is None) == (previous_commit is None), "Expected previous frontend and commit together")
    data = read(binary)
    require(digest(data) == sha256, "Candidate digest mismatch")
    elf = sections(data)
    require(commit.encode() in elf[".rodata"][1], "Candidate source commit mismatch")
    files = embedded(elf)
    notices = Notices()
    rust = rust_inventory(elf[".rodata"][1], notices)
    if cargo_messages is not None:
        target = Path(os.environ.get("CARGO_TARGET_DIR", "rust/target")).resolve()
        rust["compilerArtifacts"] = compiler_artifacts(
            cargo_messages, rust, target / "release/codex-rc", sha256
        )
    native = native_inventory(elf, rust, notices)
    require(
        history_sha is None or (prior is not None and re.fullmatch("[0-9a-f]{64}", history_sha)),
        "Invalid history input",
    )
    web, current_files, manifest = frontend(
        current, "current", notices, verified_history=history_sha is not None
    )
    require(files == current_files, "Embedded files differ from the staged frontend")
    sources = {"current": web}
    previous = None
    if prior is not None:
        require(prior.resolve() != current.resolve(), "Expected an independent previous frontend")
        sources["previous"], previous, older = frontend(prior, "previous", notices)
        require(not older or not older["retained"], "Previous build includes unverified inherited sources")
    history = {}
    if history_sha is not None:
        origins, history = inherited_inventory(
            current, prior, previous_commit, commit, history_sha, files, manifest, sources, notices
        )
    else:
        origins = provenance(files, manifest, commit, previous, previous_commit)
    identity = {"commit": commit, "previousCommit": previous_commit, "packageSha256": sha256}
    report = {
        **identity,
        "packageBytes": len(data),
        "requiresManualReview": True,
        "native": native,
        "rust": rust,
        "frontend": sources,
        "previousAssets": origins,
        **history,
        "embedded": files,
        "webCode": {k: v for k, v in files.items() if k.endswith((".js", ".css"))},
        "fonts": {k: v for k, v in files.items() if k.endswith(".woff2")},
        "notices": {k: v for k, v in files.items() if k.endswith("-license.txt")},
    }
    return report, {**identity, **notices.report()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--cargo-messages", type=Path)
    parser.add_argument("--frontend", type=Path, default=Path("frontend"))
    parser.add_argument("--previous-frontend", type=Path)
    parser.add_argument("--previous-commit")
    parser.add_argument("--history-sha256")
    args = parser.parse_args()
    inventory = args.output / "component-inventory.json"
    review = args.output / "notice-review.json"
    require(not inventory.exists() and not review.exists(), "Refusing to overwrite existing reports")
    report, notices = inspect(
        args.binary,
        args.commit,
        args.sha256,
        args.frontend,
        args.previous_frontend,
        args.previous_commit,
        args.cargo_messages,
        history_sha=args.history_sha256,
    )
    for path, result in ((review, notices), (inventory, report)):
        with path.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, sort_keys=True, indent=2)
            stream.write("\n")
    print(
        "Candidate review:",
        len(report["embedded"]),
        "files,",
        len(notices["components"]),
        "components,",
        len(notices["standardLicenseSources"]),
        "standard license texts for manual review",
    )


if __name__ == "__main__":
    main()
