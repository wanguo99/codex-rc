"""F24-102. Private synthetic Git refs, Linux fixtures and ephemeral signing keys."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import rust_linux_candidate as linux
import rust_linux_gate as gate
import rust_release_sign as signing
from test_rust_publish_source import commit, fixture, git

ROOT = Path(__file__).resolve().parents[1]
TAG = "v1.2.3"
ASSET = "assets/app-abcd1234.js"
TEMPLATE = b"""config_dir = "~/.codex-rc-rust-test"
port = 6202
remember_days = 30
public_registration = false
ssh_direct_only = true
"""
SERVICE = b"""[Unit]
Description=Codex RC (private Rust Linux candidate)
After=network-online.target
[Service]
Type=simple
ExecStart=%h/.local/bin/codex-rc-rust -c %h/.config/codex-rc-rust/rust-rc.toml --data-dir %h/.codex-rc-rust-test
Restart=on-failure
RestartSec=5s
UMask=0077
NoNewPrivileges=yes
[Install]
WantedBy=default.target
"""

# A tiny standalone process exercises the real PTY, TLS, restart and shutdown
# boundary. No installed service, network target or existing credential is used.
SERVER = r"""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import ssl, subprocess, sys, tomllib
port = tomllib.loads(Path(sys.argv[1]).read_text())["port"]
state = Path("state")
if not state.exists():
    state.mkdir(mode=0o700)
    subprocess.run(["/usr/bin/openssl", "req", "-x509", "-newkey", "ed25519", "-nodes",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                    "-keyout", "state/tls.key", "-out", "state/tls.crt", "-days", "1"],
                   env={"OPENSSL_CONF":"/dev/null", "TMPDIR":str(state.absolute()),
                        "TMP":str(state.absolute()), "TEMP":str(state.absolute()), "HOME":str(state.absolute())},
                   check=True, capture_output=True)
    print("Initial admin password (shown once): synthetic")
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        pages = {"/":INDEX, "/api/v2/health/ready":b'{"status":"ready"}', "/assets/app-abcd1234.js":b"app"}
        self.send_response(401 if self.path == "/api/v2/targets" else 200)
        self.end_headers()
        self.wfile.write(pages.get(self.path, b""))
with HTTPServer(("127.0.0.1", port), Handler) as http:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain("state/tls.crt","state/tls.key")
    http.socket = context.wrap_socket(http.socket, server_side=True)
    print(f"Codex RC is available at https://127.0.0.1:{port}/login", flush=True)
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        print("Application shutdown complete.")
"""


def binary(path, info, index):
    server = f"INDEX={index!r}\n" + SERVER
    export = f"""
import pathlib, sys
root = pathlib.Path(sys.argv[1])
root.mkdir(mode=0o700)
(root / "assets").mkdir(mode=0o700)
(root / "index.html").write_bytes({index!r})
(root / "sw.js").write_bytes(b"service worker")
(root / "{ASSET}").write_bytes(b"app")
"""
    program = f"""
    #include <stdio.h>
    #include <stdlib.h>
    #include <string.h>
    #include <unistd.h>
    int main(int argc, char **argv) {{
        if (argc == 2 && !strcmp(argv[1], "--package-info")) {{
            fputs({json.dumps(info.decode())}, stdout);
            return 0;
        }}
        if (argc == 3 && (!strcmp(argv[1], "-c") || !strcmp(argv[1], "--export-public-assets"))) {{
            setenv("LD_LIBRARY_PATH", {json.dumps(str(Path(sys.executable).parent.parent / "lib"))}, 1);
            const char *script = !strcmp(argv[1], "-c") ? {json.dumps(server)} : {json.dumps(export)};
            execl({json.dumps(sys.executable)}, {json.dumps(sys.executable)}, "-I", "-B", "-c", script, argv[2], NULL);
        }}
        return 1;
    }}
    """
    subprocess.run(["cc", "-fPIE", "-pie", "-x", "c", "-", "-o", path], input=program.encode(), check=True)
    return linux.digest(path)


def save(root, name, data):
    path = root / name
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else signing.encoded(data))
    path.chmod(0o600)
    return path


class Gate(unittest.TestCase):
    def setUp(self, *, tag=TAG, web_version=None, tagged=True):
        self.create(tag, web_version=web_version, tagged=tagged)

    def create(self, tag, *, web_version=None, tagged=True):
        linux.offline()
        self.tmp = fixture(self)
        self.repo = self.tmp / "source"
        self.repo.mkdir(mode=0o700)
        git(self.repo, "init", "-q", "-b", "main")
        self.first = commit(self.repo, "first")
        self.web_version = web_version
        self.tagged = tagged
        save(self.repo, "frontend/package.json", {"version": web_version or tag[1:]})
        save(self.repo, "frontend/package-lock.json", b"web")
        self.previous = commit(self.repo, "previous")
        self.secret = Ed25519PrivateKey.generate()
        self.public = self.secret.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        self.key = self.tmp / "synthetic.pem"
        self.output = self.tmp / "signed"
        self.candidate = self.tmp / "candidate"
        self.old = self.tmp / "previous/codex-rc"
        self.archive = self.tmp / "archive"
        self.dist = self.tmp / "dist"
        self.options = {}
        self.version(tag)

    def version(self, tag, *, change=None):
        self.rust_version = version = tag[1:]
        files = {
            "rust/Cargo.toml": f'[package]\nversion="{version}"\n'.encode(),
            "frontend/package.json": {"version": self.web_version or version},
            "backend/codex_rc/__init__.py": f'__version__ = "{version}"\n'.encode(),
            "docs/api-v2.json": {"info": {"version": version}},
            f"docs/releases/{tag}.md": b"Fixture release notes",
            gate.PUBLIC_KEY: self.public,
            "rust/src/schema.sql": b"PRAGMA user_version=25;\n",
            "rust/Cargo.lock": b"rust",
            "frontend/package-lock.json": b"web",
            "examples/rust-rc.toml": TEMPLATE,
            "examples/rust-rc.service": SERVICE,
            "LICENSE": (ROOT / "LICENSE").read_bytes(),
            "docs/rust-rc-linux.md": b"Fixture guide",
        }
        for name, data in (files | (change or {})).items():
            save(self.repo, name, data)
        self.sha = commit(self.repo, tag)
        self.ref = "refs/heads/main"
        if self.tagged:
            self.ref = "refs/tags/" + tag
            git(self.repo, "update-ref", self.ref, self.sha)
        self.options = dict(
            source=self.repo,
            event="push" if self.tagged else "workflow_dispatch",
            ref=self.ref,
            commit=self.sha,
            baseline=self.previous,
        )

    def build(self, *, previous_version=None, previous_schema=25, reuse_previous=False):
        if previous_version is None:
            previous_version = "1.2.2" if self.tagged else self.rust_version
        version = self.rust_version
        old_index = b'previous<script src="/assets/app-abcd1234.js"></script>'
        index = b'<script src="/assets/app-abcd1234.js"></script>'
        files = {"index.html": index, "sw.js": b"service worker", ASSET: b"app"}
        for name, data in files.items():
            save(self.dist, name, data)
        hashes = {name: linux.sha(value) for name, value in files.items()}
        prior_hashes = hashes | {"index.html": linux.sha(old_index)}
        old_hash = None
        for where, sha, mode in (
            (self.old.parent, self.previous, "build"),
            (self.candidate, self.sha, "update"),
        ):
            info = dict(
                commit=sha,
                rustCommit=sha,
                webCommit=sha,
                buildProfile=mode,
                version=previous_version if mode == "build" else version,
                webVersion=self.web_version or (previous_version if mode == "build" else version),
                arch="x86_64",
                os="linux",
                schemaVersion=previous_schema if mode == "build" else 25,
                apiVersion=2,
                coreSessionsOnly=True,
                updateKeySha256=linux.sha(self.public),
                exampleSha256=linux.sha(TEMPLATE),
                frontendSha256=linux.web_digest(prior_hashes if mode == "build" else hashes),
                frontendFiles=len(hashes),
                sqliteVersion="3.54.1",
            )
            if mode == "build" and reuse_previous:
                old_info, old_hash, _ = signing.predecessor(self.old)
                self.assertEqual(old_info, info)
                continue
            raw = save(where, signing.INFO, info).read_bytes()
            digest = binary(where / "codex-rc", raw, old_index if mode == "build" else index)
            evidence = dict(
                sourceCommit=sha,
                profile=mode,
                binarySha256=digest,
                packageInfoSha256=linux.sha(raw),
                release=False,
            )
            if old_hash is None:
                old_hash = digest
            else:
                evidence.update(previousCommit=self.previous, previousBinarySha256=old_hash)
            save(where, signing.EVIDENCE, evidence)
        base = dict(
            commit=self.sha, previousCommit=self.previous, packageSha256=digest, requiresManualReview=True
        )
        web = {
            label: dict(
                packages={label + "/node_modules/vue": {}},
                version=self.web_version or (previous_version if label == "previous" else version),
                lockSha256=linux.sha(b"web"),
                indexSha256=linux.sha(page),
            )
            for label, page in (("current", index), ("previous", old_index))
        }
        inventory = dict(
            **base,
            packageBytes=(self.candidate / "codex-rc").stat().st_size,
            embedded=hashes,
            frontend=web,
            previousAssets={ASSET: "shared"},
            fonts={},
            notices={},
            webCode={key: value for key, value in hashes.items() if key.endswith(".js")},
            rust=dict(
                target="x86_64-unknown-linux-gnu",
                version=version,
                lockSha256=linux.sha(b"rust"),
                packages={"fixture-1": {"version": "1"}},
            ),
            native=dict(rustc="compiler", builderPackages={"c": "1"}, sqlite={"VERSION": "3.54.1"}),
        )
        text = "Synthetic notice"
        checksum = linux.sha(text.encode())
        components = {
            name: {checksum: "LICENSE"}
            for name in [
                "compiler",
                "builder/c@1",
                "rust/fixture@1",
                "sqlite@3.54.1",
                "current/node_modules/vue",
                "previous/node_modules/vue",
            ]
        }
        save(self.candidate, signing.INVENTORY, inventory)
        save(
            self.candidate,
            signing.REVIEW,
            dict(
                **base,
                missingTexts=[],
                components=components,
                standardLicenseSources={},
                textsBySha256={checksum: text},
            ),
        )
        evidence.update(
            componentInventorySha256=linux.digest(self.candidate / signing.INVENTORY),
            noticeReviewSha256=linux.digest(self.candidate / signing.REVIEW),
        )
        save(self.candidate, signing.EVIDENCE, evidence)
        save(
            self.candidate,
            signing.SUMS,
            b"".join(signing.checksum(name, linux.digest(self.candidate / name)) for name in signing.TESTED),
        )
        linux.assemble(self.candidate, self.archive, self.sha, self.dist, root=self.repo)
        self.options.update(candidate=self.candidate, previous=self.old, archive_dir=self.archive)

    def make_key(self, key=None):
        save(
            self.tmp,
            self.key.name,
            (key or self.secret).private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            ),
        )

    def sign(self, receipt):
        return gate.sign(
            **self.options, tested_sha256=receipt["testedSha256"], key=self.key, output=self.output
        )

    def test_actual_replacement_then_sign_same_archive_without_reexecuting(self):
        self.build()
        original = (self.archive / linux.ARCHIVE).read_bytes()
        self.assertFalse(self.key.exists())
        receipt = gate.check(**self.options, dist=self.dist)
        self.assertEqual(receipt["archiveSha256"], linux.sha(original))
        with self.assertRaises(FileNotFoundError):
            self.sign(receipt)
        self.make_key(Ed25519PrivateKey.generate())
        with self.assertRaises(ValueError):
            self.sign(receipt)
        self.make_key()
        with patch.object(linux, "package_info", side_effect=AssertionError("Signing ran candidate")):
            result = self.sign(receipt)
        self.assertTrue(result["latest"])
        self.assertFalse(result["publish"] or result["prerelease"])
        self.assertEqual(set(os.listdir(self.output)), signing.OUTPUTS)
        self.assertEqual((self.output / signing.ARCHIVE).read_bytes(), original)
        self.assertEqual(result["manifest"]["tag"], TAG)
        with self.assertRaises(ValueError):
            self.sign(receipt)

    def test_dispatch_on_a_tag_never_signs_or_authorizes_a_push(self):
        self.build()
        self.options["event"] = "workflow_dispatch"
        receipt = gate.check(**self.options)
        self.assertFalse(receipt["signing"] or receipt["publish"])
        with patch.object(signing, "sign", side_effect=AssertionError("Manual signing")):
            with self.assertRaisesRegex(ValueError, "Dispatch"):
                self.sign(receipt)
            self.options["event"] = "push"
            with self.assertRaisesRegex(ValueError, "approval"):
                self.sign(receipt)
        self.assertFalse(self.output.exists())

    def test_preview_is_never_latest(self):
        self.version("v1.2.4-rc.2")
        self.build()
        receipt = gate.check(**self.options, dist=self.dist)
        self.make_key()
        result = self.sign(receipt)
        self.assertTrue(result["prerelease"])
        self.assertFalse(result["latest"] or result["publish"])

    def test_cli_stages_and_bad_approval(self):
        def cli(action, *, fail=False, **extra):
            args = [sys.executable, "-B", gate.__file__, action]
            for option, value in (self.options | extra).items():
                args.extend(["--" + option.replace("_", "-"), str(value)])
            result = subprocess.run(args, capture_output=True, timeout=35)
            self.assertEqual(result.returncode, int(fail), result.stderr)
            if fail:
                self.assertNotIn(os.fsencode(self.tmp), result.stderr)
                self.assertFalse(result.stdout)
            else:
                return json.loads(result.stdout)

        self.assertEqual(cli("plan")["previous"], self.previous)
        self.build()
        receipt = cli("check", dist=self.dist)
        self.make_key()
        cli("sign", fail=True, key=self.key, output=self.output, tested_sha256="0" * 64)
        self.assertFalse(self.output.exists())
        signed = cli("sign", key=self.key, output=self.output, tested_sha256=receipt["testedSha256"])
        self.assertEqual(signed["manifest"]["sha256"], receipt["archiveSha256"])
        self.assertFalse(signed["publish"])
        self.key.unlink()
        self.assertEqual(cli("verify", output=self.output, tested_sha256=receipt["testedSha256"]), signed)
        cli("verify", fail=True, output=self.output, tested_sha256="0" * 64)

    def test_failed_final_verification_leaves_no_handoff(self):
        self.build()
        receipt = gate.check(**self.options, dist=self.dist)
        self.make_key()
        with (
            patch.object(signing, "verified_bundle", side_effect=ValueError("fixture")),
            self.assertRaises(ValueError),
        ):
            self.sign(receipt)
        self.assertFalse(self.output.exists())

    def test_real_loopback_probe_checks_anonymous_boundary_and_asset_bytes(self):
        for before, after in (("401 if", "200 if"), ('b"app"', 'b"wrong"')):
            with self.subTest(after=after), patch.dict(globals(), SERVER=SERVER.replace(before, after)):
                with tempfile.TemporaryDirectory(dir=self.tmp) as folder:
                    root = Path(folder)
                    exe = root / "codex-rc"
                    binary(exe, b"fixture", b"previous")
                    with self.assertRaisesRegex(ValueError, "Unexpected loopback|Old asset"):
                        gate.startup(
                            exe, root, linux.sha(b"previous"), {ASSET: linux.sha(b"app")}, fresh=True
                        )

    def test_change_after_tests_even_with_new_outer_hash_is_rejected(self):
        self.build()
        receipt = gate.check(**self.options, dist=self.dist)
        self.make_key()
        archive = self.archive / linux.ARCHIVE
        content = bytearray(archive.read_bytes())
        content[4] ^= 1  # Different gzip mtime, identical tar entries.
        archive.write_bytes(content)
        (self.archive / linux.OUTER).write_bytes(signing.checksum(linux.ARCHIVE, linux.sha(content)))
        with self.assertRaisesRegex(ValueError, "approval"):
            self.sign(receipt)
        self.assertFalse(self.output.exists())

    def test_wrong_baseline_failed_replacement_and_changed_inputs(self):
        self.build()
        with self.assertRaisesRegex(ValueError, "predecessor"):
            gate.check(**(self.options | dict(baseline=self.first)), dist=self.dist)
        with (
            patch.object(gate, "startup", side_effect=RuntimeError("Failed to start")),
            self.assertRaises(RuntimeError),
        ):
            gate.check(**self.options, dist=self.dist)

        def change(*args):
            (self.candidate / "codex-rc").write_bytes(b"changed")

        with patch.object(gate, "replacement", side_effect=change), self.assertRaises(ValueError):
            gate.check(**self.options, dist=self.dist)
        self.assertFalse(self.output.exists())

    def test_post_shutdown_change_or_failed_rollback_never_returns_a_receipt(self):
        self.build()
        original = gate.startup
        for broken, message in ((2, "binary changed"), (3, "Rollback changed TLS")):
            count = 0

            def alter(exe, root, *args, **kwargs):
                nonlocal count
                original(exe, root, *args, **kwargs)
                count += 1
                if count == broken:
                    changed = exe if broken == 2 else root / "state/tls.crt"
                    changed.chmod(0o600)
                    changed.write_bytes(b"changed")

            with self.subTest(broken=broken), patch.object(gate, "startup", side_effect=alter):
                with self.assertRaisesRegex(ValueError, message):
                    gate.check(**self.options)
                self.assertEqual(count, broken)

    def test_manual_branch_and_invalid_event_ref_or_version(self):
        branch = dict(event="workflow_dispatch", ref="refs/heads/main")
        result = gate.plan(**(self.options | branch))
        self.assertFalse(result["signing"] or result["publish"])
        self.assertEqual(result["previous"], self.previous)
        for change in (
            {"event": "pull_request"},
            {"ref": "refs/heads/main"},
            {"ref": "refs/tags/v1.2.3-rcx"},
            {"ref": "refs/tags/v1.2.3^"},
            {"ref": "refs/tags/v1.2.4"},
            {"ref": "refs/tags/v1.2.3/../"},
            {"commit": self.previous},
            {"baseline": self.sha},
            {"baseline": "untrusted"},
            {"event": "workflow_dispatch", "ref": "refs/remotes/fake/main"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                gate.plan(**(self.options | change))
        self.version("v0.0.5")
        with self.assertRaises(ValueError):
            gate.plan(**self.options)  # Historical pin cannot be overridden by the selected fallback.

    def test_missing_notes_and_inconsistent_version_sources(self):
        for n, (name, value) in enumerate(
            (
                ("frontend/package.json", {"version": "0.0.0"}),
                ("rust/Cargo.toml", b'[package]\nversion="0.0.0"'),
                ("docs/api-v2.json", {"info": {"version": "0.0.0"}}),
                ("backend/codex_rc/__init__.py", b'# __version__ = "1.2.3"\n'),
                ("docs/releases/v1.2.8.md", b" \n"),
            )
        ):
            self.version("v1.2." + str(n + 4), change={name: value})
            with self.subTest(name=name), self.assertRaises(ValueError):
                gate.plan(**self.options)
        (self.repo / "docs/releases/v1.2.8.md").unlink()
        git(self.repo, "add", "-u")
        missing = commit(self.repo, "without notes")
        git(self.repo, "update-ref", self.ref, missing)
        with self.assertRaises(FileNotFoundError):
            gate.plan(**(self.options | dict(commit=missing)))

    def test_changed_checkout_and_unrelated_tag_target(self):
        git(self.repo, "update-ref", self.ref, self.first)
        with self.assertRaises(ValueError):
            gate.plan(**self.options)
        git(self.repo, "update-ref", self.ref, self.sha)
        (self.repo / "frontend/package.json").write_text("{}")
        with self.assertRaises(ValueError):
            gate.plan(**self.options)


if __name__ == "__main__":
    unittest.main()
