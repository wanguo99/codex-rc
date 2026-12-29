"""F24-161. Synthetic public assets and an ephemeral process in a network-none builder."""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import select
import shlex
import ssl
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rust_previous_index as index

ROOT = Path(__file__).resolve().parents[1]
OLDER, OLD, NEW = ("a" * 40, "b" * 40, "c" * 40)
RAW = b'<html><head><script src="/assets/app-12345678.js"></script>\n</head><body>fixture</body></html>\n'
STAMP = f'<meta name="codex-rc-build" content="{OLD}">\n'.encode()
PAGE = RAW.replace(b"</head>", STAMP + b"</head>")


def digest(data):
    return sha256(data).hexdigest()


def encoded(obj):
    return (json.dumps(obj, sort_keys=True) + "\n").encode()


BASELINE = dict(commit=NEW, previousCommit=OLD, previousIndexSha256=digest(RAW))
REPORT = dict(commit=OLD, currentIndexSha256=digest(PAGE), previousCommit=OLDER)


class EquivalenceTests(unittest.TestCase):
    def test_strict_bytes_and_build_identity(self):
        index.verify_packaged_predecessor(PAGE, REPORT, BASELINE)
        for name, body in {
            "body": PAGE.replace(b"fixture", b"changed"),
            "trailing byte": PAGE + b" ",
            "whitespace": PAGE.replace(STAMP, b" " + STAMP),
            "crlf": PAGE.replace(STAMP, STAMP.replace(b"\n", b"\r\n")),
            "no newline": PAGE.replace(STAMP, STAMP.rstrip()),
            "double newline": PAGE.replace(STAMP, STAMP + b"\n"),
            "missing": RAW,
            "duplicate": PAGE.replace(STAMP, STAMP * 2),
            "wrong build": PAGE.replace(OLD.encode(), OLDER.encode()),
            "uppercase": PAGE.replace(OLD.encode(), OLD.upper().encode()),
            "position": RAW.replace(b"<head>", b"<head>" + STAMP),
            "after head": RAW.replace(b"</head>", b"</head>" + STAMP),
            "extra attribute": PAGE.replace(b"<meta ", b"<meta data-extra='1' "),
            "wrong field": PAGE.replace(b"content=", b"value="),
            "quotes": PAGE.replace(b'"codex-rc-build"', b"'codex-rc-build'"),
            "mixed case": PAGE.replace(b"codex-rc-build", b"Codex-RC-Build"),
            "reordered": PAGE.replace(STAMP, f'<meta content="{OLD}" name="codex-rc-build">\n'.encode()),
        }.items():
            # A matching package digest alone cannot justify even a one-byte edit.
            with self.subTest(name=name), self.assertRaises(ValueError):
                index.verify_packaged_predecessor(
                    body, REPORT | {"currentIndexSha256": digest(body)}, BASELINE
                )

    def test_marker_must_be_a_unique_head_element_even_with_matching_raw_hash(self):
        for raw in (
            b"<body></head></body>",
            b"<head><!-- </head> --></html>",
            b"<head><script>x='</head>'</script>",
            b'<head><meta name="codex&#45;rc-build"></head>',
            b"<head><head></head>",
            b"<head></head></head>",
        ):
            html = raw.replace(b"</head>", STAMP + b"</head>", 1)
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                index.verify_packaged_predecessor(
                    html,
                    REPORT | {"currentIndexSha256": digest(html)},
                    BASELINE | {"previousIndexSha256": digest(raw)},
                )

    def test_commit_or_either_index_changed_or_missing(self):
        for key, values in {
            "commit": (OLDER, OLD.upper(), True, None),
            "currentIndexSha256": (digest(RAW), digest(PAGE).upper(), 1, None),
            "rustCommit": (OLDER,),
            "webCommit": (OLDER,),
        }.items():
            for value in values:
                with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                    index.verify_packaged_predecessor(PAGE, REPORT | {key: value}, BASELINE)
        for key, values in {
            "previousCommit": (NEW, OLDER, OLD.upper(), OLD[:-1], OLD + "\n", "z" * 40, 1, None),
            "previousIndexSha256": (digest(PAGE), digest(PAGE + b" "), digest(RAW).upper(), b"", None),
            "commit": (OLD, "invalid"),
        }.items():
            for value in values:
                with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                    index.verify_packaged_predecessor(PAGE, REPORT, BASELINE | {key: value})
        for old, new in (({}, BASELINE), ({"commit": OLD}, BASELINE), (REPORT, {}), (REPORT, None)):
            with self.assertRaises(ValueError):
                index.verify_packaged_predecessor(PAGE, old, new)


# The same disposable executable runs the HTTP fixture and the two independent
# maintenance commands. Its trace proves ordering without replacing the client.
PROGRAM = r"""
from pathlib import Path
import os, sys
root = Path(sys.argv[1]).parent
action = sys.argv[2]
def trace(value):
    with (root / "trace").open("a") as f:
        f.write(value + "\n")
if action in ("--package-info", "--export-public-assets"):
    if not all(os.environ[k] == os.getcwd() for k in ("TMPDIR","TMP","TEMP","HOME","XDG_CACHE_HOME")):
        sys.exit(4)
    trace(action)
    if action == "--package-info" and len(sys.argv) == 3:
        sys.stdout.buffer.write((root/"report").read_bytes())
        if (root/"warning").exists():
            sys.stderr.write("fixture diagnostic")
        sys.exit(1 if (root/"fail").exists() else 0)
    if action == "--export-public-assets" and len(sys.argv) == 4:
        import shutil
        shutil.copytree(root/"previous/dist",sys.argv[3])
        sys.exit(0)
    sys.exit(3)
if action != "--serve":
    sys.exit(2)
from http.server import BaseHTTPRequestHandler, HTTPServer
import ssl
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_GET(self):
        trace(f'GET {self.path} {self.headers.get("Accept-Encoding")}')
        page = (root / ("first" if not self.server.count else "second")).read_bytes()
        self.server.count += 1
        mode = (root/"mode").read_text()
        self.send_response(302 if mode=="redirect" else 200)
        if mode=="redirect":
            self.send_header("Location", "/different")
        if mode=="encoded":
            self.send_header("Content-Encoding", "gzip")
        if mode=="transfer":
            self.send_header("Transfer-Encoding", "gzip")
        if mode=="replace" and self.server.count==2:
            (root/"previous-exe").write_bytes(b"replaced")
        if mode=="change-manifest" and self.server.count==2:
            (root/"manifest").write_bytes(b"{}")
        size = len(page) + int(mode=="truncated")
        self.send_header("Content-Length", str(2**25 if mode=="oversize" else size))
        self.send_header("Content-Type", "text/plain" if mode=="plain" else "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(page)
with HTTPServer(("127.0.0.1", 0), Handler) as server:
    server.count = 0
    if sys.argv[3]=="tls":
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(root/"cert", root/"key")
        server.socket = context.wrap_socket(server.socket, server_side=True)
    print(server.server_port, flush=True)
    server.serve_forever()
"""

TWO_GETS = ["GET / identity", "GET / identity"]
INFO = TWO_GETS + ["--package-info"]


class ProbeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=index.linux.offline())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.previous = self.root / "previous-exe"
        lib = str(Path(sys.executable).resolve().parents[1] / "lib")
        command = shlex.join([sys.executable, "-IB", "-c", PROGRAM])
        self.previous.write_text(
            f'#!/bin/sh\nexport LD_LIBRARY_PATH={shlex.quote(lib)}\nexec {command} "$0" "$@"\n'
        )
        self.previous.chmod(0o700)
        self.binary = digest(self.previous.read_bytes())
        self.report = self.root / "report"
        self.report.write_bytes(encoded(REPORT))
        self.manifest = self.root / "manifest"
        self.manifest.write_bytes(encoded(BASELINE))
        self.trace = self.root / "trace"
        self.cert = self.root / "cert"

    def certificate(self, name="cert"):
        subprocess.run(
            [
                "/usr/bin/openssl",
                "req",
                "-x509",
                "-newkey",
                "ed25519",
                "-nodes",
                "-subj",
                "/CN=fixture",
                "-addext",
                "subjectAltName=IP:127.0.0.1",
                "-keyout",
                self.root / "key",
                "-out",
                self.root / name,
                "-days",
                "1",
            ],
            env={**os.environ, "OPENSSL_CONF": "/dev/null"},
            check=True,
            timeout=10,
            capture_output=True,
        )

    @contextmanager
    def serve(self, first=PAGE, second=None, mode="ok", tls=False):
        self.trace.write_bytes(b"")
        (self.root / "first").write_bytes(first)
        (self.root / "second").write_bytes(first if second is None else second)
        (self.root / "mode").write_text(mode)
        with subprocess.Popen(
            [self.previous, "--serve", "tls" if tls else "http"],
            cwd=self.root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as child:
            try:
                self.assertTrue(select.select([child.stdout], [], [], 10)[0])
                port = child.stdout.readline()
                if not port:
                    self.fail(child.stderr.read().decode())
                self.assertGreater(int(port), 10000)
                yield int(port)
            finally:
                child.kill()
                child.wait(timeout=5)

    def calls(self):
        return self.trace.read_text().splitlines()

    def probe(self, port, **options):
        params = dict(
            previous=self.previous,
            manifest=BASELINE,
            fixture_port=port,
            fixture_http=True,
            runtime="python",
            binary_sha256=self.binary,
        )
        return index.probe(**(params | options))

    def cli(self, port, *extra, manifest_sha=None):
        return subprocess.run(
            [
                sys.executable,
                "-IB",
                index.__file__,
                "--previous",
                self.previous,
                "--runtime",
                "python",
                "--binary-sha256",
                self.binary,
                "--fixture-port",
                str(port),
                "--fixture-http",
                "--manifest",
                self.manifest,
                "--manifest-sha256",
                manifest_sha or digest(self.manifest.read_bytes()),
                *extra,
            ],
            cwd=self.root,
            timeout=15,
            capture_output=True,
        )

    def portable_chain(self):
        def dist(name):
            path = self.root / name / "dist"
            (path / "assets").mkdir(parents=True)
            (path / "assets/app-12345678.js").write_bytes(b"console.log('fixture')")
            (path / "index.html").write_bytes(
                RAW.replace(b"fixture", name.encode()) if name != "previous" else RAW
            )
            (path / "sw.js").write_bytes(b"/* fixture */")
            return path

        older, old, new = map(dist, ("older", "previous", "new"))
        # Keep the candidate's previousIndexSha256 bound to the unstamped build.
        for source, target, prior, commit in ((old, new, OLD, NEW), (older, old, OLDER, OLD)):
            subprocess.run(
                [
                    "node",
                    ROOT / "frontend/scripts/prepare-portable-release.mjs",
                    source,
                    target,
                    prior,
                    commit,
                ],
                cwd=self.root,
                check=True,
                capture_output=True,
                timeout=15,
            )
        self.manifest.write_bytes((new / "portable-release.json").read_bytes())
        self.report.write_bytes((old / "portable-release.json").read_bytes())
        self.assertEqual((old / "index.html").read_bytes(), PAGE)
        self.assertEqual(json.loads(self.manifest.read_bytes())["previousIndexSha256"], digest(RAW))
        return old

    def test_real_packager_and_python_cli_preserve_files(self):
        old = self.portable_chain()
        inputs = [
            self.previous,
            self.manifest,
            self.report,
            *self.root.glob("*/dist/index.html"),
            *self.root.glob("*/dist/portable-release.json"),
        ]
        before = [p.read_bytes() for p in inputs]
        with self.serve((old / "index.html").read_bytes()) as port:
            result = self.cli(port, "--package-info-sha256", digest(self.report.read_bytes()))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(self.calls(), INFO)
        self.assertEqual([p.read_bytes() for p in inputs], before)
        self.assertEqual(
            json.loads(result.stdout),
            dict(
                runtime="python",
                transport="http",
                certificateDerSha256=None,
                match="build-marker",
                previousCommit=OLD,
                previousBinary=self.binary,
                previousIndexSha256=digest(RAW),
                firstSha256=digest(PAGE),
                secondSha256=digest(PAGE),
                previousPackageInfoSha256=digest(self.report.read_bytes()),
            ),
        )

    def test_direct_match_skips_command_and_checks_two_reads(self):
        self.report.unlink()
        with self.serve(RAW) as port:
            result = self.probe(port, runtime="rust")
        self.assertEqual(result["match"], "exact")
        self.assertIsNone(result["previousPackageInfoSha256"])
        self.assertEqual(result["firstSha256"], result["secondSha256"])
        self.assertEqual(self.calls(), TWO_GETS)

    def test_exact_stamped_rust_baseline_still_checks_marker_and_commit(self):
        self.report.unlink()
        with self.serve() as port:
            meta = BASELINE | {"previousIndexSha256": digest(PAGE)}
            self.assertEqual(self.probe(port, runtime="rust", manifest=meta)["match"], "exact")
            with self.assertRaises(ValueError):
                self.probe(port, runtime="rust", manifest=meta | {"previousCommit": OLDER})
            self.assertEqual(self.calls(), TWO_GETS * 2)

    def test_two_reads_must_agree_even_if_one_matches_exactly(self):
        for first, second in ((PAGE, RAW), (RAW, PAGE), (PAGE, PAGE + b" "), (RAW, RAW + b" ")):
            with self.subTest(first=first, second=second), self.serve(first, second) as port:
                with self.assertRaisesRegex(ValueError, "changed between"):
                    self.probe(port)
                self.assertEqual(self.calls(), TWO_GETS)

    def test_wrong_body_or_manifest_even_with_live_matching_report(self):
        for body, manifest in (
            (PAGE + b" ", BASELINE),
            (PAGE.replace(b"fixture", b"text"), BASELINE),
            (PAGE.replace(STAMP, STAMP * 2), BASELINE),
            (PAGE, BASELINE | {"previousIndexSha256": digest(b"unrelated")}),
            (PAGE, BASELINE | {"previousCommit": OLDER}),
        ):
            self.report.write_bytes(encoded(REPORT | {"currentIndexSha256": digest(body)}))
            with self.subTest(body=body, manifest=manifest), self.serve(body) as port:
                with self.assertRaises(ValueError):
                    self.probe(port, manifest=manifest)
                self.assertEqual(self.calls(), INFO)

    def test_command_or_report_failures_do_not_grant_equivalence(self):
        with self.serve() as port:
            for data in (
                b"{}",
                b'{"commit":0,' + encoded(REPORT)[1:],
                b'{"extra":NaN,' + encoded(REPORT)[1:],
                encoded(REPORT | {"commit": OLDER}),
                encoded(REPORT | {"currentIndexSha256": digest(RAW)}),
                encoded({"commit": OLD}),
                b"[]",
                b"bad",
            ):
                self.report.write_bytes(data)
                with self.subTest(data=data), self.assertRaises(ValueError):
                    self.probe(port)
            self.report.write_bytes(encoded(REPORT))
            with self.assertRaisesRegex(ValueError, "report changed"):
                self.probe(port, package_info_sha256=digest(b"other"))
            for flag in ("fail", "warning"):
                path = self.root / flag
                path.touch()
                result = self.cli(port)
                self.assertEqual(result.returncode, 1)
                self.assertFalse(result.stdout)
                self.assertNotIn(b"fixture diagnostic", result.stderr)
                self.assertNotIn(os.fsencode(self.root), result.stderr)
                path.unlink()
        self.assertNotIn("--export-public-assets", self.calls())

    def test_reject_binary_or_manifest_replacement(self):
        with self.serve(mode="change-manifest") as port:
            stale = self.cli(port, manifest_sha=digest(b"previous manifest"))
            self.assertEqual(stale.returncode, 1)
            self.assertFalse(stale.stdout)
            self.assertEqual(self.calls(), [])
            result = self.cli(port)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(result.stdout)
            self.assertIn(b"manifest changed", result.stderr)
        with self.serve(mode="replace") as port:
            with self.assertRaisesRegex(ValueError, "binary changed"):
                self.probe(port)
            self.assertEqual(self.calls(), TWO_GETS)

    def test_transport_rejects_redirects_and_encoded_or_partial_responses(self):
        for mode in ("redirect", "encoded", "transfer", "truncated", "oversize", "plain"):
            with self.subTest(mode=mode), self.serve(mode=mode) as port:
                with self.assertRaises(ValueError):
                    self.probe(port)
                self.assertEqual(self.calls(), TWO_GETS[:1])

    def test_only_explicit_offline_fixture(self):
        with patch("socket.create_connection", side_effect=AssertionError("unexpected connection")):
            for port in (True, 0, 7002, 8001, 10000, 65536, "localhost", "http://127.0.0.1:32000/", 32001.0):
                with self.subTest(port=port), self.assertRaises(ValueError):
                    self.probe(port)
            for change in (
                {"fixture_http": False},
                {"fixture_http": 1},
                {"tls_cert": self.cert},
                {"runtime": "other"},
                {"binary_sha256": "a" * 64},
                {"manifest": {}},
                {"previous": Path("relative")},
                {"manifest": None},
            ):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    self.probe(32000, **change)
            with patch("os.listdir", return_value=["lo", "eth0"]), self.assertRaises(ValueError):
                self.probe(32000)
            with patch("os.geteuid", return_value=0), self.assertRaises(ValueError):
                self.probe(32000)

    def test_tls_requires_the_fixture_certificate(self):
        self.certificate("other")
        self.certificate()
        bundle = self.root / "multiple"
        bundle.write_bytes(self.cert.read_bytes() + (self.root / "other").read_bytes())
        with self.serve(tls=True) as port:
            with self.assertRaisesRegex(ValueError, "one fixture certificate"):
                self.probe(port, fixture_http=False, tls_cert=bundle)
            with self.assertRaises(ssl.SSLCertVerificationError):
                self.probe(port, fixture_http=False, tls_cert=self.root / "other")
            self.assertEqual(self.calls(), [])
            self.probe(port, fixture_http=False, tls_cert=self.cert)
            self.assertEqual(self.calls(), INFO)

    def rust_report(self, dist):
        tree = {
            p.relative_to(dist).as_posix(): sha256(p.read_bytes()).digest()
            for p in dist.rglob("*")
            if p.is_file()
        }
        web = digest(b"".join(k.encode() + b"\0" + v for k, v in sorted(tree.items())))
        report = dict(commit=OLD, webCommit=OLD, rustCommit=OLD, frontendFiles=len(tree), frontendSha256=web)
        self.report.write_bytes(encoded(report))

    def test_rust_export_needs_its_own_accurate_manifest_even_with_correct_tree(self):
        dist = self.portable_chain()
        manifest = dist / "portable-release.json"
        release = json.loads(manifest.read_bytes())
        with self.serve() as port:
            for bad in (release | {"currentIndexSha256": digest(RAW)}, release | {"commit": OLDER}, None):
                if bad:
                    manifest.write_bytes(encoded(bad))
                else:
                    manifest.unlink()
                self.rust_report(dist)
                with self.subTest(manifest=bad), self.assertRaises(ValueError):
                    self.probe(port, runtime="rust")
            self.assertEqual(self.calls(), (INFO + ["--export-public-assets"]) * 3)

    def test_rust_gate_tls_and_actual_export_bound_to_full_tree(self):
        dist = self.portable_chain()
        self.certificate()
        self.rust_report(dist)
        signed = dict(
            runtime="rust",
            commit=NEW,
            previous=OLD,
            binary="e" * 64,
            previousBinary=self.binary,
            previousPackageInfoSha256=digest(self.report.read_bytes()),
        )
        inventory = dict(
            commit=NEW,
            previousCommit=OLD,
            packageSha256=signed["binary"],
            frontend={"previous": {"indexSha256": digest(RAW)}},
        )
        with self.serve(tls=True) as port:

            def check(record):
                return index.probe_rust(
                    self.previous, record, inventory, fixture_port=port, tls_cert=self.cert
                )

            with self.assertRaises(ValueError):
                check(signed | {"previous": OLDER})
            with self.assertRaises(ValueError):
                check(signed | {"previousPackageInfoSha256": None})
            self.assertEqual(self.calls(), [])
            result = check(signed)
            self.assertEqual(result["transport"], "https")
            self.assertEqual(
                result["certificateDerSha256"], digest(ssl.PEM_cert_to_DER_cert(self.cert.read_text()))
            )
            self.assertEqual(result["match"], "build-marker")
            self.assertEqual(self.calls(), INFO + ["--export-public-assets"])
            self.assertEqual(result["previousPackageInfoSha256"], signed["previousPackageInfoSha256"])
            (dist / "sw.js").write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "tree mismatch"):
                check(signed)

    def test_rust_explicit_index_and_invalid_fields_cannot_fall_back(self):
        info = REPORT | {"rustCommit": OLD, "webCommit": OLD}
        self.report.write_bytes(encoded(info))
        with self.serve() as port:
            self.probe(port, runtime="rust")
            for change in (
                {"webCommit": OLDER},
                {"rustCommit": None},
                {"currentIndexSha256": None},
                {"currentIndexSha256": digest(RAW)},
            ):
                self.report.write_bytes(encoded(info | change))
                with self.subTest(change=change), self.assertRaises(ValueError):
                    self.probe(port, runtime="rust")
            self.assertNotIn("--export-public-assets", self.calls())


if __name__ == "__main__":
    unittest.main()
