"""F24-077. Check a disposable Rust service against its own private build in a network-none container."""

import argparse
import base64
from contextlib import closing, contextmanager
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
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rust_linux_candidate import (
    FINGERPRINT,
    ROOT,
    REPORTS,
    checked_history,
    Rejected,
    check_package,
    check_template,
    digest,
    document,
    offline,
    package_info,
    read,
    require,
    retained,
    sha,
    workbench,
)

SHELL = {
    "/": "index.html",
    "/login": "index.html",
    "/central/": "index.html",
    "/central/login": "index.html",
    "/sw.js": "sw.js",
    "/central/sw.js": "sw.js",
}
ENCODINGS = {".gz": "gzip", ".br": "br"}


def get(connection, path, status=200, *, accept="identity", headers=None, limit=65536):
    connection.request("GET", path, headers={"Accept-Encoding": accept, **(headers or {})})
    response = connection.getresponse()
    require(response.status == status, f"Expected HTTP {status} for {path}, got {response.status}")
    require(response.getheader("Set-Cookie") is None, "Anonymous request received a session")
    body = response.read(limit + 1)
    require(len(body) <= limit, "Unexpected response size")
    return response.headers, body


def asset(connection, path, name, expected, encoding=None):
    headers, body = get(connection, path, accept=encoding or "identity", limit=len(expected))
    require(body == expected, f"Unexpected resource bytes for {path}")
    require(headers.get("Content-Encoding") == encoding, "Unexpected content encoding")
    media = headers.get_content_type()
    if name.endswith(".js"):
        require(media in {"text/javascript", "application/javascript"}, "Incorrect JavaScript type")
    elif name.endswith(".css"):
        require(media == "text/css", "Incorrect CSS type")
    elif name == "index.html":
        require(media == "text/html", "Incorrect entry type")
    if FINGERPRINT.fullmatch(name) and name.endswith((".js", ".css")):
        require(
            headers.get("Cache-Control") == "public, max-age=31536000, immutable"
            and headers.get("Vary") == "Accept-Encoding",
            "Wrong immutable asset headers",
        )
    else:
        require(headers.get("Cache-Control") == "no-store", "Unexpected entry caching")


def probe_origin(connection, origin, files):
    for endpoint, expected in (("live", "ok"), ("ready", "ready")):
        _, body = get(connection, "/api/v2/health/" + endpoint)
        require(document(body) == {"status": expected}, "Service health mismatch")
    _, body = get(connection, "/api/v2/deployment")
    deployment = document(body)
    require(
        deployment["apiVersion"] == 2 and deployment["coreSessionsOnly"] is True,
        "Unexpected Rust deployment",
    )
    get(connection, "/api/v2/targets", 401)
    for missing in (
        "/api/v1/threads",
        "/codex-rc",
        "/README.md",
        "/rust-rc.toml",
        "/portable-release.json",
        "/package-info.json",
        "/build-evidence.json",
        "/component-inventory.json",
        "/notice-review.json",
        "/SHA256SUMS",
        "/rust-rc.toml.example",
        "/rust-rc.service",
    ):
        get(connection, missing, 404)
    for path, name in SHELL.items():
        asset(connection, path, name, files[name])
    count = encoded = 0
    for name, data in sorted(files.items()):
        if name in {"index.html", "sw.js", "portable-release.json"}:
            continue
        suffix = Path(name).suffix
        if suffix in ENCODINGS:
            plain = name.removesuffix(suffix)
            require(plain in files and FINGERPRINT.fullmatch(plain), "Orphan encoding")
            asset(connection, "/" + plain, plain, data, ENCODINGS[suffix])
            get(connection, "/" + name, 404)
            encoded += 1
        else:
            asset(connection, "/" + name, name, data)
            count += 1

    # Use a complete RFC 6455 upgrade. A malformed handshake's 400 is not an
    # authentication verdict. HTTPConnection never follows redirects or stores cookies.
    get(
        connection,
        "/api/v2/events",
        403,
        headers={
            "Upgrade": "websocket",
            "Connection": "Upgrade",
            "Sec-WebSocket-Key": base64.b64encode(os.urandom(16)).decode("ascii"),
            "Sec-WebSocket-Version": "13",
            "Origin": origin,
        },
    )
    return count, encoded


def verify_service(origins, port, certificate, files):
    # This standalone acceptance fixture has no external service or arbitrary URL mode.
    allowed = {f"https://{host}:{port}" for host in ("127.0.0.1", "localhost")}
    require(origins and set(origins) <= allowed and len(set(origins)) == len(origins), "Invalid origins")
    context = ssl.create_default_context(cafile=str(certificate))
    checks = []
    for origin in origins:
        host = urlsplit(origin).hostname
        with closing(HTTPSConnection(host, port, context=context, timeout=8)) as connection:
            checks.append(probe_origin(connection, origin, files))
    return checks


def config_template(binary, development):
    template = binary.with_name("rust-rc.toml.example")
    if not os.path.lexists(template):
        template = ROOT / "examples/rust-rc.toml"
    if not os.path.lexists(template) and development:
        # The small, read-only unit runner mounts dist and scripts only.
        return b'config_dir="~/.codex-rc-rust-test"\nssh_direct_only=true\n'
    raw = read(template)
    check_template(raw)
    return raw


@contextmanager
def service(binary, root, template):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origins = [f"https://127.0.0.1:{port}", f"https://localhost:{port}"]
    home = root / "home"
    tmp = root / "scratch"
    config = home / ".config/codex-rc-rust/rust-rc.toml"
    state = home / ".codex-rc-rust-test"
    home.mkdir(mode=0o700)
    tmp.mkdir(mode=0o700)
    config.parent.mkdir(parents=True, mode=0o700)
    config.write_bytes(template)
    config.chmod(0o600)
    env = {
        "HOME": str(home),
        "XDG_CACHE_HOME": str(tmp),
        "TMPDIR": str(tmp),
        "TEMP": str(tmp),
        "TMP": str(tmp),
        "SQLITE_TMPDIR": str(tmp),
        "CODEX_RC_PORT": str(port),
        "CODEX_RC_UPDATE_CHECKS": "0",
        "CODEX_RC_ORIGINS": ",".join(origins),
    }
    command = [binary, "-c", config, "--data-dir", state]
    # First-run output stays inside this anonymous PTY. No login or SSH target is needed.
    master, slave = pty.openpty()
    try:
        try:
            child = subprocess.Popen(
                command,
                cwd=root,
                env=env,
                stdin=slave,
                stdout=slave,
                stderr=subprocess.DEVNULL,
                umask=0o077,
            )
        finally:
            os.close(slave)
        try:
            deadline = time.monotonic() + 35
            tail = b""
            while b"Codex RC is available" not in tail:
                require(child.poll() is None and time.monotonic() < deadline, "Isolated startup failed")
                if select.select([master], [], [], 0.25)[0]:
                    tail = tail[-32:] + os.read(master, 4096)
            del tail
            require(state.stat().st_mode & 0o777 == 0o700, "Unexpected state directory mode")

            def run_probe(spec):
                return subprocess.run(
                    [*command, "--probe-service"],
                    cwd=root,
                    env={**env, "CODEX_RC_ORIGINS": spec},
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=60,
                )

            with socket.socket() as reserved:
                reserved.bind(("127.0.0.1", 0))
                absent = "https://127.0.0.1:" + str(reserved.getsockname()[1])
                failed = run_probe(",".join([origins[0], absent]))
                require(failed.returncode == 1 and not failed.stdout, "Failed origin accepted")
            verified = run_probe(",".join(origins))
            require(verified.returncode == 0 and not verified.stderr, "Native HTTPS probe failed")
            yield origins, port, state / "tls.crt", document(verified.stdout)
            require(child.poll() is None, "Isolated service exited prematurely")
        finally:
            if child.poll() is None:
                child.terminate()  # The user unit's normal SIGTERM stop.
                try:
                    child.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        require(child.returncode == 0, "Isolated service did not stop cleanly")
    finally:
        os.close(master)
    checked = subprocess.run(
        [*command, "--check"],
        cwd=root,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=15,
        umask=0o077,
    )
    require(checked.returncode == 0, "Offline configuration check failed after shutdown")


def exercise(binary, dist, *, development=False, expected_commit=None):
    parent = offline()
    before = digest(binary)
    files = workbench(dist)
    template = config_template(binary, development)
    raw = package_info(binary, development=development)
    commit = None
    if raw is not None:
        info = document(raw)
        commit = info["commit"]
        check_package(
            info,
            commit if expected_commit is None else expected_commit,
            {name: sha(data) for name, data in files.items()},
        )
        require(info["exampleSha256"] == sha(template), "Candidate template differs")
        packaged = binary.with_name("package-info.json")
        if os.path.lexists(packaged):
            require(read(packaged, 65536) == raw, "Packaged report differs from executable")
    evidence = binary.with_name("build-evidence.json")
    history = None
    if os.path.lexists(evidence):
        raw_evidence = read(evidence)
        if "previousEvidenceSha256" in document(raw_evidence):
            history = checked_history(
                {
                    evidence.name: raw_evidence,
                    **{name: read(binary.with_name(name)) for name in REPORTS},
                }
            )
    prior, _ = retained(files, commit, history=history)
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        with service(binary, Path(tmp), template) as (origins, port, cert, native):
            results = verify_service(origins, port, cert, files)
            require(
                native
                == {
                    "origins": len(origins),
                    "status": "verified",
                    "assetsPerOrigin": results[0][0],
                    "anonymousTargets": 401,
                    "anonymousEvents": 403,
                },
                "Native service report mismatch",
            )
    require(digest(binary) == before and workbench(dist) == files, "Changed probe inputs")
    return {
        "packageVerified": raw is not None,
        "origins": len(results),
        "assetsPerOrigin": results[0][0],
        "encodingsPerOrigin": results[0][1],
        "retained": sum(group == "retained" for group in prior.values()),
        "shared": sum(group == "shared" for group in prior.values()),
        "anonymousTargets": 401,
        "anonymousEvents": 403,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    identity = parser.add_mutually_exclusive_group()
    identity.add_argument("--commit", help="Expected full source commit for a candidate")
    identity.add_argument(
        "--development", action="store_true", help="Allow a debug binary without release identity"
    )
    args = parser.parse_args()
    try:
        result = exercise(
            args.binary.absolute(), args.dist, development=args.development, expected_commit=args.commit
        )
    except Rejected as exc:
        parser.exit(1, f"Isolated Rust release probe failed. {exc}\n")
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        HTTPException,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(1, f"Isolated Rust release probe failed ({type(exc).__name__}).\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
