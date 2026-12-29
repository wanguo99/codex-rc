"""F24-161. Compare two live fixture responses with a verified predecessor baseline.

The caller authenticates the candidate and starts its measured predecessor in
a disposable, network-none builder. Pass the portable release manifest to
probe(), or the checked Rust gate reports to probe_rust(). Only a mismatched
but stable page needs an independent --package-info invocation. Never use
this evidence in place of release signature or replacement checks.
"""

import argparse
from html.parser import HTMLParser
import http.client
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rust_linux_candidate as linux
from rust_linux_candidate import Rejected, require, sha

INDEX_LIMIT = 16 << 20
REPORT_LIMIT = 2 << 20


def _document(data):
    def invalid(_):
        raise Rejected("Invalid report number")

    require(0 < len(data) <= REPORT_LIMIT, "Empty or oversized report")
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=linux.unique, parse_constant=invalid)
    require(isinstance(obj, dict), "Expected a report object")
    return obj


def _baseline(manifest):
    require(isinstance(manifest, dict), "Missing candidate manifest")
    commit = manifest.get("previousCommit")
    digest = manifest.get("previousIndexSha256")
    require(isinstance(commit, str) and linux.COMMIT.fullmatch(commit), "Invalid previous commit")
    require(isinstance(digest, str) and linux.SHA256.fullmatch(digest), "Invalid previous index digest")
    if "commit" in manifest:
        current = manifest["commit"]
        require(
            isinstance(current, str) and linux.COMMIT.fullmatch(current) and current != commit,
            "Invalid candidate commit",
        )
    return commit, digest


class _Head(HTMLParser):
    """Exclude lookalikes inside comments, scripts or outside the real head."""

    def __init__(self):
        super().__init__()
        self.opened = self.closed = False
        self.markers = []

    def handle_starttag(self, tag, attrs):
        if tag == "head":
            require(not self.opened, "Duplicate head")
            self.opened = True
        if tag == "body":
            require(self.closed, "Misplaced head")
        if tag == "meta" and any(k == "name" and (v or "").lower() == "codex-rc-build" for k, v in attrs):
            require(self.opened and not self.closed, "Misplaced build marker")
            self.markers.append(self.get_starttag_text())

    def handle_endtag(self, tag):
        if tag == "head":
            require(self.opened and not self.closed, "Unexpected head terminator")
            self.closed = True


def _unstamped(html, commit):
    # The only editable bytes are the exact insertion and its single LF.
    raw = linux.clean_index(html, commit)
    head = _Head()
    try:
        head.feed(html.decode("utf-8"))
        head.close()
    except (AssertionError, UnicodeError):
        raise Rejected("Malformed previous HTML") from None
    require(
        head.closed and head.markers == [f'<meta name="codex-rc-build" content="{commit}">'],
        "Expected one build marker in head",
    )
    return raw


def verify_packaged_predecessor(html, previous, manifest):
    """Pure counterpart of portable-bundle-smoke's check, also active under -O."""
    commit, baseline = _baseline(manifest)
    require(isinstance(html, bytes) and 0 < len(html) <= INDEX_LIMIT, "Invalid previous response")
    require(isinstance(previous, dict) and previous.get("commit") == commit, "Previous commit mismatch")
    for key in ("rustCommit", "webCommit"):
        require(previous.get(key, commit) == commit, "Conflicting previous build identity")
    require(previous.get("currentIndexSha256") == sha(html), "Previous package index mismatch")
    require(sha(_unstamped(html, commit)) == baseline, "Previous baseline mismatch")


def _get(port, tls):
    # No proxy, cookies, redirects, hostname or path supplied by the caller.
    if tls is None:
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    else:
        context, certificate = tls
        client = http.client.HTTPSConnection("127.0.0.1", port, timeout=5, context=context)
    try:
        if tls is not None:
            client.connect()
            require(client.sock.getpeercert(binary_form=True) == certificate, "Wrong fixture certificate")
        client.request("GET", "/", headers={"Accept-Encoding": "identity", "Connection": "close"})
        with client.getresponse() as response:
            require(response.status == 200, "Previous index HTTP failure")
            require(
                response.getheader("Content-Encoding", "identity").lower() == "identity",
                "Encoded previous index",
            )
            if "Content-Type" in response.headers:
                require(response.headers.get_content_type() == "text/html", "Unexpected index type")
            if "Transfer-Encoding" in response.headers:
                require(
                    response.getheader("Transfer-Encoding").lower() == "chunked" and response.chunked,
                    "Unexpected transfer encoding",
                )
            length = response.getheader("Content-Length")
            if length is not None:
                require(
                    length.isascii()
                    and length.isdecimal()
                    and 0 < int(length) <= INDEX_LIMIT
                    and "Transfer-Encoding" not in response.headers,
                    "Invalid previous index length",
                )
            body = response.read(INDEX_LIMIT + 1)
            require(
                0 < len(body) <= INDEX_LIMIT and (length is None or int(length) == len(body)),
                "Incomplete or oversized previous index",
            )
            return body
    finally:
        client.close()


def _invoke(previous, binary_sha256, root, *args):
    require(linux.digest(previous) == binary_sha256, "Previous binary changed")
    env = {name: str(root) for name in ("HOME", "TMPDIR", "TMP", "TEMP", "SQLITE_TMPDIR", "XDG_CACHE_HOME")}
    result = subprocess.run(
        [previous, *args],
        env=env,
        cwd=root,
        umask=0o077,
        timeout=70,
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )
    require(result.returncode == 0 and not result.stderr, "Previous command failed or warned")
    return result.stdout


def _report(previous, binary_sha256, scratch, runtime, info_sha256, commit):
    with tempfile.TemporaryDirectory(dir=scratch) as temp:
        root = Path(temp)
        data = _invoke(previous, binary_sha256, root, "--package-info")
        digest = sha(data)
        require(info_sha256 is None or digest == info_sha256, "Previous package report changed")
        info = _document(data)
        require(info.get("commit") == commit, "Previous commit mismatch")
        if runtime == "python":
            require("rustCommit" not in info, "Expected a historical Python report")
        else:
            require(info.get("rustCommit") == info.get("webCommit") == commit, "Rust/Web commit mismatch")
            if "currentIndexSha256" not in info:
                # Current Rust reports bind the entire embedded tree. Retrieve
                # its own manifest, never synthesize a digest from HTTP bytes.
                dist = root / "public"
                require(
                    not _invoke(previous, binary_sha256, root, "--export-public-assets", dist),
                    "Unexpected public export output",
                )
                files = linux.workbench(dist)
                require(
                    type(info.get("frontendFiles")) is int
                    and info["frontendFiles"] == len(files)
                    and info.get("frontendSha256") == linux.web_digest({k: sha(v) for k, v in files.items()}),
                    "Previous embedded tree mismatch",
                )
                manifest = _document(files.get("portable-release.json", b""))
                require(
                    manifest.get("commit") == commit
                    and manifest.get("currentIndexSha256") == sha(files["index.html"]),
                    "Previous embedded index mismatch",
                )
                info["currentIndexSha256"] = manifest["currentIndexSha256"]
        return info, digest


def probe(
    previous,
    manifest,
    *,
    fixture_port,
    runtime,
    binary_sha256,
    package_info_sha256=None,
    tls_cert=None,
    fixture_http=False,
):
    """Use an explicit ephemeral IPv4 loopback fixture, with either TLS or opt-in HTTP.

    manifest is the already authenticated candidate's previousCommit and
    previousIndexSha256. The binary pin is independent of the HTTP response.
    """
    scratch = linux.offline()
    require(type(fixture_port) is int and 10000 < fixture_port <= 65535, "Expected ephemeral fixture port")
    require(
        type(fixture_http) is bool and fixture_http == (tls_cert is None),
        "Choose a fixture certificate or explicit fixture HTTP",
    )
    require(runtime in ("rust", "python"), "Unknown predecessor runtime")
    commit, baseline = _baseline(manifest)
    require(
        isinstance(previous, Path)
        and previous.is_absolute()
        and os.access(previous, os.X_OK)
        and linux.digest(previous) == binary_sha256,
        "Wrong previous executable",
    )
    if package_info_sha256 is not None:
        require(
            isinstance(package_info_sha256, str) and linux.SHA256.fullmatch(package_info_sha256),
            "Invalid package report pin",
        )
    tls = None
    if tls_cert is not None:
        require(isinstance(tls_cert, Path) and tls_cert.is_absolute(), "Expected fixture certificate path")
        pem = linux.read(tls_cert, 65536).decode("ascii")
        require(pem.count("-----BEGIN CERTIFICATE-----") == 1, "Expected one fixture certificate")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cadata=pem)
        tls = context, ssl.PEM_cert_to_DER_cert(pem)

    first = _get(fixture_port, tls)
    second = _get(fixture_port, tls)
    require(first == second, "Previous index changed between HTTP requests")
    first_sha = sha(first)
    report_sha = None
    if first_sha != baseline:
        info, report_sha = _report(previous, binary_sha256, scratch, runtime, package_info_sha256, commit)
        verify_packaged_predecessor(first, info, manifest)
    elif b"codex-rc-build" in first.lower():
        # An exactly matching, already stamped Rust baseline still has one identity.
        _unstamped(first, commit)
    require(_baseline(manifest) == (commit, baseline), "Candidate baseline changed")
    require(linux.digest(previous) == binary_sha256, "Previous binary changed")
    return dict(
        runtime=runtime,
        transport="http" if tls is None else "https",
        certificateDerSha256=None if tls is None else sha(tls[1]),
        match="exact" if report_sha is None else "build-marker",
        previousCommit=commit,
        previousIndexSha256=baseline,
        previousBinary=binary_sha256,
        firstSha256=first_sha,
        secondSha256=sha(second),
        previousPackageInfoSha256=report_sha,
    )


def probe_rust(previous, manifest, inventory, *, fixture_port, tls_cert):
    """Adapter for rust_linux_gate.replacement's checked manifest and component inventory."""
    require(
        manifest["runtime"] == "rust"
        and manifest["commit"] == inventory["commit"]
        and manifest["binary"] == inventory["packageSha256"]
        and manifest["previous"] == inventory["previousCommit"]
        and isinstance(manifest.get("previousPackageInfoSha256"), str)
        and linux.SHA256.fullmatch(manifest["previousPackageInfoSha256"]),
        "Inconsistent Rust candidate evidence",
    )
    source = dict(
        commit=manifest["commit"],
        previousCommit=manifest["previous"],
        previousIndexSha256=inventory["frontend"]["previous"]["indexSha256"],
    )
    return probe(
        previous,
        source,
        fixture_port=fixture_port,
        tls_cert=tls_cert,
        runtime="rust",
        binary_sha256=manifest["previousBinary"],
        package_info_sha256=manifest["previousPackageInfoSha256"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--previous", type=Path, required=True, help="Measured absolute predecessor executable"
    )
    parser.add_argument("--runtime", required=True, choices=("rust", "python"))
    parser.add_argument("--binary-sha256", required=True)
    parser.add_argument("--package-info-sha256", help="Expected raw --package-info digest on mismatch")
    parser.add_argument(
        "--manifest", type=Path, required=True, help="Verified candidate portable-release.json"
    )
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--fixture-port", type=int, required=True)
    transport = parser.add_mutually_exclusive_group(required=True)
    transport.add_argument("--tls-cert", type=Path)
    transport.add_argument("--fixture-http", action="store_true")
    args = vars(parser.parse_args())
    try:
        linux.offline()
        path = args.pop("manifest")
        data = linux.read(path, REPORT_LIMIT)
        require(sha(data) == args.pop("manifest_sha256"), "Wrong candidate manifest")
        result = probe(manifest=_document(data), **args)
        require(linux.read(path, REPORT_LIMIT) == data, "Candidate manifest changed")
    except Rejected as exc:
        parser.exit(1, f"Previous index rejected. {exc}\n")
    except (
        OSError,
        ValueError,
        KeyError,
        RuntimeError,
        subprocess.SubprocessError,
        http.client.HTTPException,
    ):
        parser.exit(1, "Previous index probe failed.\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
