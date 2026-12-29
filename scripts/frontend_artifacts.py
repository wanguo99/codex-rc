"""Replay the FE13.2 assembly checks on the 9b68fa97 baseline.

Native Devtool builds use scripts/build/artifacts.py and the HTTPS assets manifest.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

ORIGIN = "9b68fa976d734ff71ae3ac42d74d9a41b14510c9"
WEB = {"origin": "frontend", "rust": "rust-frontend"}


def require(value, reason):
    if not value:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def sources(web, mode):
    sha = git("rev-parse", "HEAD")
    name = WEB[web]
    revision = ORIGIN if web == "origin" else sha
    paths = (
        name,
        "backend",
        "requirements.lock",
        "docs/api-v2.json",
        "docs/events-v2.json",
        "docs/product-inventory",
    )
    for path in paths:
        ref = revision if path == name else ORIGIN
        require(
            git("rev-parse", f"{ref}:{path}") == git("rev-parse", f"HEAD:{path}"),
            f"Unexpected source for {path}",
        )
    require(not git("status", "--porcelain", "--untracked-files=no"), "Modified tracked source")
    return {
        "mode": mode,
        "group": f"{web}-origin",
        "checkout": sha,
        "frontend": {
            "path": name,
            "source": revision,
            "tree": git("rev-parse", f"HEAD:{name}"),
            "lockSha256": digest(Path(name, "package-lock.json").read_bytes()),
        },
        "backend": {
            "path": "backend",
            "source": ORIGIN,
            "tree": git("rev-parse", "HEAD:backend"),
            "lockSha256": digest(Path("requirements.lock").read_bytes()),
        },
    }


def manifest(root):
    require(root.is_dir() and not root.is_symlink(), "Missing or linked dist directory")
    files = {}
    for path in sorted(root.rglob("*")):
        require(not path.is_symlink(), "Linked resource")
        if path.is_dir():
            continue
        require(path.is_file(), "Unexpected resource type")
        name = path.relative_to(root).as_posix()
        files[name] = digest(path.read_bytes())
    require({"index.html", "manifest.webmanifest", "sw.js"} <= files.keys(), "Incomplete static bundle")
    html = (root / "index.html").read_text()
    entries = re.findall(r'(?:src|href)="/(assets/[^"]+)"', html)
    require(entries and all(entry in files for entry in entries), "Broken HTML entry references")
    # Use the same Node runtime as the Vite compressor, including Brotli.
    subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            """
import { readFileSync } from 'node:fs'
import { brotliDecompressSync, gunzipSync } from 'node:zlib'
const names = new Set(JSON.parse(readFileSync(0)))
for (const name of names) {
  if (!name.endsWith('.gz') && !name.endsWith('.br')) continue
  const original = name.slice(0, -3)
  const unpack = name.endsWith('.gz') ? gunzipSync : brotliDecompressSync
  if (!names.has(original) || !unpack(readFileSync(name)).equals(readFileSync(original))) {
    throw Error('Invalid compressed resource: ' + name)
  }
}
""",
        ],
        cwd=root,
        input=json.dumps(list(files)),
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    return files


def fingerprint(files):
    checksum = hashlib.sha256()
    for name, value in sorted(files.items()):
        checksum.update(name.encode() + b"\0" + bytes.fromhex(value))
    return checksum.hexdigest()


def verify_files(expected, actual):
    if expected != actual:
        changed = sorted(
            name for name in expected.keys() | actual.keys() if expected.get(name) != actual.get(name)
        )
        raise ValueError(f"Resource mismatch ({len(changed)} entries): {changed[:3]}")


def write_report(path, data):
    with path.open("x") as stream:
        json.dump(data, stream, sort_keys=True, indent=2)
        stream.write("\n")


def stage(web, mode, report):
    data = sources(web, mode)
    original = Path(WEB[web], "dist")
    files = manifest(original)
    require("portable-release.json" not in files, "Expected a clean Vite build")
    target = Path("frontend/dist")
    if web == "rust":
        # This is a fresh, disposable checkout. Never merge into an existing dist.
        require(not target.exists() and not target.is_symlink(), "Existing original dist")
        shutil.copytree(original, target)
        verify_files(files, manifest(target))
    data.update(files=files, manifestSha256=fingerprint(files))
    write_report(report, data)


def verify_binary(web, mode, report, binary):
    from PyInstaller.archive.readers import CArchiveReader

    data = json.loads(report.read_bytes())
    source = sources(web, mode)
    require(all(data.get(k) == v for k, v in source.items()), "Different build source")
    require(fingerprint(data["files"]) == data["manifestSha256"], "Damaged source manifest")
    dist = Path("frontend/dist")
    final = manifest(dist)
    if mode == "build":
        verify_files(data["files"], final)
    else:
        metadata = json.loads((dist / "portable-release.json").read_bytes())
        require(
            metadata["commit"] == data["checkout"] and metadata["currentIndexSha256"] == final["index.html"],
            "Invalid release metadata",
        )
        expected = dict(data["files"])
        insertion = f'<meta name="codex-rc-build" content="{data["checkout"]}">\n</head>'
        html = (dist / "index.html").read_text()
        require(
            html.count(insertion) == 1
            and digest(html.replace(insertion, "</head>").encode()) == expected["index.html"],
            "Unexpected release HTML",
        )
        expected["index.html"] = final["index.html"]
        verify_files(expected, {name: final.get(name) for name in expected})
    archive = CArchiveReader(str(binary))
    embedded = {
        name.removeprefix("web/"): digest(archive.extract(name))
        for name in archive.toc
        if name.startswith("web/")
    }
    verify_files(final, embedded)
    write_report(
        report.with_name("frontend-embedded.json"),
        {
            "checkout": data["checkout"],
            "group": data["group"],
            "binarySha256": digest(binary.read_bytes()),
            "inputManifestSha256": data["manifestSha256"],
            "embeddedManifestSha256": fingerprint(embedded),
            "files": embedded,
        },
    )


def verify_served(client, report):
    """Compare the actual loopback HTTPS response bytes, including negotiated sidecars."""
    data = json.loads(report.read_bytes())
    expected = data["files"]
    require(fingerprint(expected) == data["embeddedManifestSha256"], "Damaged embedded manifest")
    require(
        "index.html" in expected
        and any(name.endswith(".css") for name in expected)
        and any(name.endswith(".js") for name in expected),
        "Missing Web entry points",
    )
    count = 0
    for name, value in sorted(expected.items()):
        if name == "portable-release.json":
            require(client.get("/" + name).status_code == 404, "Internal release metadata is public")
            continue
        require(
            name in {"index.html", "sw.js", "manifest.webmanifest"}
            or re.fullmatch(r"(?:assets|icons)/[\w.-]+", name),
            f"Unknown public asset: {name}",
        )
        encoding = {".gz": "gzip", ".br": "br"}.get(Path(name).suffix)
        path = "" if name == "index.html" else name
        if encoding:
            path = name[:-3]
            require(path in expected, "Missing original for an encoded resource")
        with client.stream(
            "GET", "/" + path, headers={"Accept-Encoding": encoding or "identity"}
        ) as response:
            require(response.status_code == 200, f"Missing served asset: {name}")
            require(response.headers.get("content-encoding") == encoding, f"Encoding mismatch: {name}")
            require(digest(b"".join(response.iter_raw())) == value, f"Served asset mismatch: {name}")
        count += 1
    print(f"PASS {data['group']} {count} public responses at {data['checkout']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("web", choices=WEB)
    parser.add_argument("mode", choices=("build", "test", "package", "update"))
    parser.add_argument("report", type=Path)
    parser.add_argument("--binary", type=Path)
    args = parser.parse_args()
    if args.binary:
        verify_binary(args.web, args.mode, args.report, args.binary)
    else:
        stage(args.web, args.mode, args.report)


if __name__ == "__main__":
    main()
