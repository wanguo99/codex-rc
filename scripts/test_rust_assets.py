"""F01-032..035. Compare the same bundled workbench on two disposable HTTPS services."""

import argparse
import base64
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import serialization

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from codex_rc.static_assets import FINGERPRINTED, accepted_encodings
from rust_cli import free_port
from rust_diff import check, private_environment, start_rust
from rust_diff_python import start_python

IMMUTABLE = "public, max-age=31536000, immutable"
SUFFIX = {"br": ".br", "gzip": ".gz"}


@contextmanager
def service(dist, binary=None):
    with TemporaryDirectory() as tmp, private_environment(Path(tmp)):
        root, port = Path(tmp), free_port()
        if binary:
            config = root / "test.toml"
            config.write_text(f"port={port}\nconfig_dir='state'\n")
            config.chmod(0o600)
            server = start_rust(root, port, binary)
        else:
            server = start_python(root, port, dist)
        with server as (initial, cert, _):
            tls = ssl.create_default_context(cafile=str(cert))
            public_key = x509.load_pem_x509_certificate(cert.read_bytes()).public_key()
            spki = public_key.public_bytes(
                serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
            )
            url = f"https://127.0.0.1:{port}"
            subprocess.run(
                [
                    "node",
                    Path(__file__).with_name("rust_assets_browser.mjs"),
                    url,
                    base64.b64encode(hashlib.sha256(spki).digest()).decode("ascii"),
                ],
                check=True,
                timeout=55,
            )
            print(
                "PASS",
                "Rust" if binary else "Python",
                "Chromium worker install, update check and offline legacy login shell",
                flush=True,
            )
            with httpx.Client(base_url=url, verify=tls, trust_env=False, timeout=10) as client:
                del client.headers["accept-encoding"]
                yield client, initial


def exercise(dist, client, initial, *, rust):
    results = []

    def request(path, file=None, *, accept="br,gzip", method="GET", status=200):
        label = f"{method} {path} {accept}"
        encoding = None
        cached = file and file.parent == dist / "assets" and FINGERPRINTED.fullmatch(file.name)
        if cached:
            for name in accepted_encodings(accept or ""):
                candidate = file.with_name(file.name + SUFFIX[name])
                if candidate.is_file():
                    encoding, file = name, candidate
                    break
        headers = {"accept-encoding": accept} if accept is not None else {}
        with client.stream(method, path, headers=headers) as response:
            # Never let transparent client decompression mask wrong variants or wrong file bytes.
            body = b"".join(response.iter_raw())
            h = response.headers
            check(response.status_code == status, f"{label} status {response.status_code}")
            check(h["cache-control"] == (IMMUTABLE if cached else "no-store"), f"{label} cache")
            check(h.get("vary") == ("Accept-Encoding" if cached else None), f"{label} vary")
            check(h.get("content-encoding") == encoding, f"{label} encoding")
            check(h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY", label)
            if file:
                check(body == (b"" if method == "HEAD" else file.read_bytes()), f"{label} bytes")
                check(int(h["content-length"]) == file.stat().st_size, f"{label} length")
            results.append((label, h.get("content-type")))

    for path in ("/", "/login", "/central/", "/central/login"):
        request(path, dist / "index.html")
        request(path, method="HEAD", status=405)
    for path in ("/sw.js", "/central/sw.js"):
        request(path, dist / "sw.js")
    manifest = dist / "manifest.webmanifest"
    request("/manifest.webmanifest", manifest)
    icons = {"/icons/icon-192.png", "/icons/icon-512.png", "/icons/icon.svg"}
    declared = {icon["src"] for icon in json.loads(manifest.read_bytes())["icons"]}
    check(bool(declared) and declared <= icons, "manifest icons")
    for icon in sorted(icons):
        request(icon, dist / icon[1:])
    for missing in (
        "/index.html",
        "/central",
        "/central/login/",
        "/central/sw.js/",
        "/central/index.html",
        "/central/assets/boot.js",
        "/central/manifest.webmanifest",
        "/icons/extra.png",
        "/icons/nested/icon.svg",
        "/assets/missing-abcdefgh.js",
        "/assets/%2E%2E/index.html",
    ):
        request(missing, status=404)
    request("/api/v2/targets", status=401)
    request("/api/v2/deployment")

    variants = []
    fallback = []
    assets = dist / "assets"
    for file in sorted(assets.rglob("*")):
        if not file.is_file() or file.suffix in SUFFIX.values():
            continue
        path = "/" + file.relative_to(dist).as_posix()
        request(path, file, accept=None)
        if FINGERPRINTED.fullmatch(file.relative_to(assets).as_posix()):
            request(path, file, accept="br")
            request(path, file, accept="gzip")
            available = [file.with_name(file.name + suffix).is_file() for suffix in SUFFIX.values()]
            if all(available):
                variants.append(file)
            if not any(available):
                fallback.append(file)
        else:
            request(path, file)
    check(variants and fallback, "expected both precompressed and uncompressed stock bundles")
    file = min(variants, key=lambda item: item.stat().st_size)
    path = "/assets/" + file.name
    for value in (
        "gzip, br",
        "gzip;q=0.8, br;q=0.4",
        "BR;Q=.4, gzip;q=.4",
        "*;q=.5",
        "br;q=0, *;q=.5",
        "br;q=0, gzip;q=0, *",
        "gzip;q=invalid, identity",
        "br;q=2, gzip;q=-1",
        "br;q=NaN, gzip;q=.2",
        "br, gzip, br;q=0",
        "identity",
    ):
        request(path + "?v=1", file, accept=value)
    request(path, file, method="HEAD")
    # Exercise a successful private response as well as the anonymous 401.
    version = client.get("/api/v2/auth/session").json()["loginVersion"]
    login = client.post(
        "/api/v2/auth/login",
        headers={"Origin": str(client.base_url).rstrip("/"), "X-RC-Login": version},
        json={"username": "admin", "password": initial},
    )
    check(login.status_code == 200 and login.headers["cache-control"] == "no-store", "login cache")
    check(client.get("/api/v2/auth/session").json()["authenticated"], "fixture session")
    request("/api/v2/auth/session")
    # Direct sidecar URLs remain private in Rust. Python's StaticFiles serves them as plain files.
    paired = tuple(results)
    for suffix in SUFFIX.values():
        if rust:
            request(path + suffix, status=404)
        else:
            request(path + suffix, file.with_name(file.name + suffix))
    return paired


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    args = parser.parse_args()
    dist = args.dist.resolve(strict=True)
    with service(dist) as reference:
        expected = exercise(dist, *reference, rust=False)
    with service(dist, args.binary.resolve(strict=True)) as candidate:
        actual = exercise(dist, *candidate, rust=True)
    for (label, mime), (other, value) in zip(expected, actual, strict=True):
        check(label == other and value == mime, f"{label} MIME mismatch")
    print(f"F01-032..035: {len(expected)} paired HTTPS checks passed; Rust denies direct .br/.gz")


if __name__ == "__main__":
    main()
