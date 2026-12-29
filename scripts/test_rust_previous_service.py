"""F24-161. Exercise one real Linux Rust predecessor in a network-none builder.

python -IB scripts/test_rust_previous_service.py BINARY --dist frontend/dist

For a stamped predecessor add --manifest NEXT/codex-rc-rust-linux-amd64.json
--inventory NEXT/component-inventory.json. These are the already authenticated
NEXT gate inputs, naming BINARY as previous. This mode requires an actual
embedded stamp and a pre-stamp baseline. It cannot pass via an exact match.
Use the predecessor's own public dist, either pristine or as embedded.
"""

import argparse
from contextlib import closing, contextmanager
import hashlib
from http.client import HTTPException, HTTPSConnection
import json
import os
from pathlib import Path
import pty
import select
import socket
import ssl
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rust_linux_candidate as linux
import rust_previous_index as previous
from rust_linux_candidate import Rejected, require


def sha(data):
    return hashlib.sha256(data).hexdigest()


def identity(binary):
    """Measure independently of both the program's report and the HTTP verifier."""
    with linux.regular(binary) as stream:
        stat = os.fstat(stream.fileno())
        header = stream.read(64)
        require(
            stat.st_mode & 0o111
            and header[:7] == b"\x7fELF\x02\x01\x01"
            and header[16:20] == b"\x03\x00\x3e\x00",
            "Expected executable Linux x64 PIE",
        )
        stream.seek(0)
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        require(os.fstat(stream.fileno()).st_ctime_ns == stat.st_ctime_ns, "Binary changed during read")
    return digest, stat.st_dev, stat.st_ino, stat.st_ctime_ns


def environment(root):
    env = {key: str(root) for key in ("HOME", "TMPDIR", "TEMP", "TMP", "SQLITE_TMPDIR", "XDG_CACHE_HOME")}
    env["CODEX_RC_UPDATE_CHECKS"] = "0"
    return env


def inspect_build(binary, before, root, dist, *, evidence_sha256=None):
    raw = linux.package_info(binary)
    info = linux.document(raw)
    commit = info["commit"]
    # The standalone verifier can mount just the executable. If its public
    # build receipts are present, they must agree with these live measurements.
    report = binary.with_name("package-info.json")
    evidence = binary.with_name("build-evidence.json")
    if os.path.lexists(report):
        require(linux.read(report, 65536) == raw, "Stale package-info file")
    history = inventory = None
    if os.path.lexists(evidence) or evidence_sha256 is not None:
        receipt = linux.read(evidence, 65536)
        record = linux.document(receipt)
        require(
            record["sourceCommit"] == commit
            and record["binarySha256"] == before[0]
            and record["packageInfoSha256"] == sha(raw),
            "Stale public build evidence",
        )
        if "previousEvidenceSha256" in record or evidence_sha256 is not None:
            require(sha(receipt) == evidence_sha256, "Expected a trusted predecessor evidence digest")
            data = {name: linux.read(binary.with_name(name), 64 << 20) for name in linux.REPORTS}
            data[evidence.name] = receipt
            history = linux.checked_history(data)
            inventory = linux.document(data["component-inventory.json"])
            require(
                inventory["commit"] == commit and inventory["packageSha256"] == before[0],
                "Reports belong to another predecessor",
            )
    destination = root / "export"
    result = subprocess.run(
        [binary, "--export-public-assets", destination],
        cwd=root,
        env=environment(root),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=45,
        umask=0o077,
    )
    require(result.returncode == 0 and not result.stdout and not result.stderr, "Public export failed")
    files = linux.workbench(destination)
    hashes = {name: sha(data) for name, data in files.items()}
    linux.check_package(info, commit, hashes)
    if "currentIndexSha256" in info:
        require(info["currentIndexSha256"] == hashes["index.html"], "Stale package index digest")
    origins, embedded = linux.retained(files, commit, history=history)
    if inventory is not None:
        require(
            inventory["embedded"] == hashes and inventory["previousAssets"] == origins,
            "Export differs from predecessor inventory",
        )
    clean = files.copy()
    if embedded is not None:
        del clean["portable-release.json"]
        clean["index.html"] = linux.clean_index(files["index.html"], commit)
        for name, group in origins.items():
            if group == "retained":
                for suffix in ("", ".gz", ".br"):
                    clean.pop(name + suffix, None)
    require(dist == files or dist == clean, "Public dist differs from predecessor")
    require(identity(binary) == before, "Predecessor replaced during export")
    return raw, info, files, clean["index.html"]


@contextmanager
def service(binary, root, before):
    """Only observe the child we launched. Never expose the first-run PTY."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    require(port > 10000, "Expected ephemeral port")
    config = root / "fixture.toml"
    config.write_text(f"port={port}\nconfig_dir='state'\npublic_registration=false\n")
    config.chmod(0o600)
    master, slave = pty.openpty()
    try:
        try:
            child = subprocess.Popen(
                [binary, "-c", config],
                cwd=root,
                env=environment(root),
                umask=0o077,
                stdin=slave,
                stdout=slave,
                stderr=subprocess.PIPE,
            )
        finally:
            os.close(slave)
        try:
            deadline = time.monotonic() + 40
            banner = f"Codex RC is available at https://127.0.0.1:{port}/login".encode()
            console = bytearray()
            while banner not in console:
                require(child.poll() is None and time.monotonic() < deadline, "Rust startup failed")
                if select.select([master], [], [], 0.2)[0]:
                    console.extend(os.read(master, 4096))
                    require(len(console) <= 65536, "Excessive Rust startup output")
            require(console.count(b"Initial admin password") == 1, "Expected a fresh disposable profile")
            console.clear()
            state = linux.directory(root / "state")
            require(state.stat().st_mode & 0o777 == 0o700, "Expected private Rust state")

            def running():
                require(child.poll() is None, "Rust fixture exited")
                stat = os.stat(f"/proc/{child.pid}/exe")
                require(
                    (stat.st_dev, stat.st_ino, stat.st_ctime_ns) == before[1:],
                    "Running process differs from measured executable",
                )

            running()
            yield port, state / "tls.crt"
            running()
            child.terminate()
            _, errors = child.communicate(timeout=15)
            require(child.returncode == 0 and not errors, "Rust shutdown failed or emitted diagnostics")
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
            child.stderr.close()
    finally:
        os.close(master)


def read_home(port, cert):
    """Independent HTTPS client, separate from the two requests in previous.probe."""
    pem = linux.read(cert, 65536).decode("ascii")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.load_verify_locations(cadata=pem)
    with closing(HTTPSConnection("127.0.0.1", port, timeout=6, context=tls)) as client:
        client.connect()
        der = client.sock.getpeercert(binary_form=True)
        require(der == ssl.PEM_cert_to_DER_cert(pem), "Wrong Rust peer")
        client.request("GET", "/api/v2/health/ready")
        with client.getresponse() as response:
            health = response.read(4097)
            require(
                response.status == 200
                and response.getheader("Set-Cookie") is None
                and len(health) <= 4096
                and linux.document(health) == {"status": "ready"},
                "Rust fixture not ready",
            )
        client.request("GET", "/", headers={"Accept-Encoding": "identity"})
        with client.getresponse() as response:
            require(
                response.status == 200
                and response.headers.get_content_type() == "text/html"
                and response.getheader("Cache-Control") == "no-store"
                and response.getheader("Content-Encoding") is None
                and response.getheader("Set-Cookie") is None,
                "Unexpected Rust home response",
            )
            body = response.read(previous.INDEX_LIMIT + 1)
            require(0 < len(body) <= previous.INDEX_LIMIT, "Invalid Rust home size")
    return body, sha(der)


def changed(value):
    return ("1" if value[0] == "0" else "0") + value[1:]


@contextmanager
def rejects(reason):
    """Network errors, timeouts and unrelated failures never count as negative evidence."""
    try:
        yield
    except Rejected as exc:
        require(str(exc) == reason, "Unexpected rejection in predecessor exercise")
    else:
        raise Rejected("Invalid predecessor evidence accepted")


def marker_vectors(pristine, page, commit):
    """Change only in-memory copies. Rehash each variant to reach the marker checks."""
    marker = f'<meta name="codex-rc-build" content="{commit}">\n'.encode()
    stamped = pristine.replace(b"</head>", marker + b"</head>", 1)
    require(page in (pristine, stamped), "Unexpected packaged index bytes")
    source = {"previousCommit": commit, "previousIndexSha256": sha(pristine)}

    def verify(body, claimed):
        previous.verify_packaged_predecessor(body, {"commit": commit, "currentIndexSha256": claimed}, source)

    verify(stamped, sha(stamped))
    refused = []
    for name, bad in {
        "wrongCommit": stamped.replace(marker, marker.replace(commit.encode(), changed(commit).encode())),
        "duplicate": stamped.replace(marker, marker * 2),
        "position": marker + pristine,
        "field": stamped.replace(marker, marker.replace(b"content=", b"value=")),
        "extraByte": stamped + b" ",
    }.items():
        reason = "Previous baseline mismatch" if name == "extraByte" else "Invalid build marker"
        with rejects(reason):
            verify(bad, sha(bad))
        refused.append(name)
    with rejects("Previous package index mismatch"):
        verify(stamped, changed(sha(stamped)))
    refused.append("currentIndexSha256")
    return refused


def negative_probes(binary, fixture, info, body, baseline):
    # A mismatch forces a fresh pair of GETs followed by the measured binary's
    # --package-info. An unstamped build cannot supply a portable stamp manifest.
    wrong = changed(sha(body))
    if wrong == baseline:
        wrong = wrong[:-1] + changed(wrong[-1])
    source = {"previousCommit": info["commit"], "previousIndexSha256": wrong}
    refused = []
    if b"codex-rc-build" in body:
        mismatch = "Previous baseline mismatch"
    elif "currentIndexSha256" in info:
        mismatch = "Invalid build marker"
    else:
        mismatch = "Empty or oversized report"
    for name, candidate, overrides, reason in (
        ("previousIndexSha256", source, {}, mismatch),
        (
            "previousCommit",
            source | {"previousCommit": changed(info["commit"])},
            {},
            "Previous commit mismatch",
        ),
        (
            "packageInfoSha256",
            source,
            {"package_info_sha256": changed(fixture["package_info_sha256"])},
            "Previous package report changed",
        ),
        (
            "binarySha256",
            source,
            {"binary_sha256": changed(fixture["binary_sha256"])},
            "Wrong previous executable",
        ),
    ):
        with rejects(reason):
            previous.probe(binary, candidate, **(fixture | overrides))
        refused.append(name)
    return refused


def exercise(binary, dist, *, manifest=None, inventory=None, evidence_sha256=None):
    scratch = linux.offline()
    require((manifest is None) == (inventory is None), "Supply --manifest and --inventory together")
    binary = binary.absolute()
    before = identity(binary)
    reference = linux.workbench(dist)
    inputs = {path: linux.read(path) for path in (manifest, inventory) if path is not None}
    if manifest is not None:
        gate = linux.document(inputs[manifest])
        components = linux.document(inputs[inventory])
        require(gate["previousBinary"] == before[0], "Unexpected gate predecessor binary")
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        root = Path(tmp)
        raw, info, files, pristine = inspect_build(
            binary, before, root, reference, evidence_sha256=evidence_sha256
        )
        commit = info["commit"]
        if manifest is not None:
            require(
                "portable-release.json" in files and pristine != files["index.html"],
                "Stamped exercise requires a genuinely stamped Rust predecessor",
            )
            require(
                gate["previous"] == commit
                and gate["previousPackageInfoSha256"] == sha(raw)
                and components["frontend"]["previous"]["indexSha256"] == sha(pristine),
                "Wrong gate predecessor identity or pristine index",
            )
            baseline = sha(pristine)
        else:
            baseline = sha(reference["index.html"])
        with service(binary, root, before) as (port, cert):
            page, certificate = read_home(port, cert)
            require(page == files["index.html"], "Rust HTTPS differs from public export")
            fixture = dict(
                fixture_port=port,
                tls_cert=cert,
                runtime="rust",
                binary_sha256=before[0],
                package_info_sha256=sha(raw),
            )
            if manifest is not None:
                receipt = previous.probe_rust(binary, gate, components, fixture_port=port, tls_cert=cert)
            else:
                source = {"previousCommit": commit, "previousIndexSha256": baseline}
                receipt = previous.probe(binary, source, **fixture)
            stamped = sha(page) != baseline
            require(
                receipt["runtime"] == "rust"
                and receipt["transport"] == "https"
                and receipt["certificateDerSha256"] == certificate
                and receipt["previousCommit"] == commit
                and receipt["previousBinary"] == before[0]
                and receipt["previousIndexSha256"] == baseline
                and receipt["firstSha256"] == receipt["secondSha256"] == sha(page)
                and receipt["match"] == ("build-marker" if stamped else "exact")
                and receipt["previousPackageInfoSha256"] == (sha(raw) if stamped else None),
                "Live probe differs from independent observation",
            )
            negatives = negative_probes(binary, fixture, info, page, baseline)
            vectors = marker_vectors(pristine, page, commit)
            require(
                read_home(port, cert) == (page, certificate), "Rust service changed after negative probes"
            )
    after = identity(binary)
    require(
        after == before
        and linux.workbench(dist) == reference
        and all(linux.read(path) == data for path, data in inputs.items()),
        "Changed exercise inputs",
    )
    return dict(
        binarySha256Before=before[0],
        binarySha256After=after[0],
        packageInfoSha256=sha(raw),
        frontendFiles=len(files),
        callerIndexSha256=sha(page),
        exportIndexSha256=sha(files["index.html"]),
        gateInputs=manifest is not None,
        probe=receipt,
        probeRejections=negatives,
        embeddedMarker="portable-release.json" in files,
        memoryRejections=vectors,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--evidence-sha256", help="Trusted history pin from the verified predecessor archive")
    parser.add_argument(
        "--manifest", type=Path, help="Checked Rust update manifest naming the stamped predecessor"
    )
    parser.add_argument("--inventory", type=Path, help="Corresponding next candidate component inventory")
    args = parser.parse_args()
    try:
        result = exercise(**vars(args))
    except Rejected as exc:
        parser.exit(1, f"Rust predecessor service rejected. {exc}\n")
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        HTTPException,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(1, f"Rust predecessor service failed ({type(exc).__name__}).\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
