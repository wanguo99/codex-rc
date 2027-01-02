"""Private, synthetic Linux x64 packaging and HTTPS acceptance regressions."""

import base64
import gzip
import hashlib
from http.client import HTTPMessage
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rust_linux_candidate as bundle
import test_rust_release_probe as probe

COMMIT = "a" * 40
PREVIOUS = "b" * 40
ENTRY = "assets/App-ab123456.js"
OLD = "assets/SessionWorkspace-123456ab.css"
SHELL = {
    "index.html": f'<head><script src="/{ENTRY}"></script></head>'.encode(),
    "sw.js": b"/* synthetic service worker */",
    ENTRY: b"console.log(1)",
}


def encoded(value):
    return (json.dumps(value, separators=(",", ":"), sort_keys=True) + "\n").encode()


def retention(files):
    def record(name):
        return {"name": Path(name).name, "bytes": len(files[name]), "sha256": bundle.sha(files[name])}

    marker = f'<meta name="codex-rc-build" content="{COMMIT}">\n</head>'.encode()
    files["index.html"] = files["index.html"].replace(b"</head>", marker)
    return {
        "format": 1,
        "commit": COMMIT,
        "previousCommit": PREVIOUS,
        "previousIndexSha256": bundle.sha(b"previous index"),
        "currentIndexSha256": bundle.sha(files["index.html"]),
        "shared": [record(ENTRY)],
        "retained": [record(OLD)],
        "assetHistory": [sorted([Path(ENTRY).name, Path(OLD).name])],
    }


class CandidateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=bundle.offline())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.candidate = self.root / "candidate"
        self.candidate.mkdir(mode=0o700)
        self.output = self.root / "out"
        self.binary = self.candidate / "codex-rc"
        self.dist = self.root / "dist"
        self.files = dict(SHELL)
        self.make_candidate()

    def make_candidate(self, previous=False):
        source = bundle.ROOT
        if previous:
            self.files[OLD] = b".old{}"
            self.files["portable-release.json"] = encoded(retention(self.files))
        for name, data in self.files.items():
            path = self.dist / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        hashes = {name: bundle.sha(data) for name, data in self.files.items()}
        schema = re.search(rb"PRAGMA user_version=(\d+);", (source / "rust/src/schema.sql").read_bytes())
        self.info = {
            "version": tomllib.loads((source / "rust/Cargo.toml").read_text())["package"]["version"],
            "webVersion": json.loads((source / "frontend/package.json").read_bytes())["version"],
            "schemaVersion": int(schema[1]),
            "os": "linux",
            "arch": "x86_64",
            "apiVersion": 2,
            "coreSessionsOnly": True,
            "commit": COMMIT,
            "rustCommit": COMMIT,
            "webCommit": COMMIT,
            "buildProfile": "update" if previous else "package",
            "frontendSha256": bundle.web_digest(hashes),
            "frontendFiles": len(hashes),
            "exampleSha256": bundle.digest(source / "examples/rust-rc.toml"),
            "updateKeySha256": bundle.digest(source / "scripts/github-release.pub"),
            "sqliteVersion": "3.50.1",
        }
        # Use a genuine x64 PIE with just the report command. Never build or start the application here.
        program = (
            "#include <stdio.h>\n#include <string.h>\n"
            'int main(int n,char**v){if(n!=2||strcmp(v[1],"--package-info"))return 2;'
            "return fputs(" + json.dumps(encoded(self.info).decode()) + ",stdout)<0;}\n"
        )
        subprocess.run(
            ["cc", "-x", "c", "-fPIE", "-pie", "-o", self.binary, "-"], input=program.encode(), check=True
        )
        binary_sha = bundle.digest(self.binary)
        self.evidence = {
            "sourceCommit": COMMIT,
            "profile": self.info["buildProfile"],
            "binarySha256": binary_sha,
            "packageInfoSha256": bundle.sha(encoded(self.info)),
        }
        if previous:
            self.evidence.update(previousCommit=PREVIOUS, previousBinarySha256=bundle.sha(b"prior program"))
        identity = {
            "commit": COMMIT,
            "previousCommit": PREVIOUS if previous else None,
            "packageSha256": binary_sha,
            "requiresManualReview": True,
        }
        web = {
            "version": self.info["webVersion"],
            "lockSha256": bundle.digest(source / "frontend/package-lock.json"),
            "indexSha256": hashes["index.html"],
            "packages": {"current/node_modules/web@1": {"version": "1"}},
        }
        self.inventory = {
            **identity,
            "packageBytes": self.binary.stat().st_size,
            "embedded": hashes,
            "native": {
                "rustc": "rustc fixture",
                "sqlite": {"VERSION": self.info["sqliteVersion"]},
                "builderPackages": {"libc6": "test"},
            },
            "rust": {
                "version": self.info["version"],
                "lockSha256": bundle.digest(source / "rust/Cargo.lock"),
                "target": "x86_64-unknown-linux-gnu",
                "packages": {"sample-1": {"version": "1"}},
            },
            "frontend": {"current": web},
            "previousAssets": {ENTRY: "shared", OLD: "retained"} if previous else {},
            "webCode": {name: value for name, value in hashes.items() if name.endswith((".js", ".css"))},
            "fonts": {},
            "notices": {},
        }
        labels = ["rustc fixture", "sqlite@3.50.1", "builder/libc6@test", "rust/sample@1", *web["packages"]]
        if previous:
            labels.append("previous/node_modules/web@1")
            self.inventory["frontend"]["previous"] = {
                **web,
                "packages": {labels[-1]: {"version": "1"}},
                "indexSha256": bundle.sha(b"previous index"),
            }
        notice = "Synthetic notice\r\n"
        key = bundle.sha(notice.encode())
        self.review = {
            **identity,
            "missingTexts": [],
            "textsBySha256": {key: notice},
            "components": {name: {key: "LICENSE"} for name in labels},
            "standardLicenseSources": {},
        }
        self.save()

    def save(self, include_reports=False):
        metadata = (self.info, self.evidence, self.inventory, self.review)
        for name, item in zip(bundle.INPUTS[1:] + bundle.REPORTS, metadata, strict=True):
            (self.candidate / name).write_bytes(encoded(item))
        names = bundle.INPUTS + (bundle.REPORTS if include_reports else ())
        (self.candidate / "SHA256SUMS").write_text(
            "".join(f"{bundle.digest(self.candidate / name)}  {name}\n" for name in names)
        )

    def assemble(self, **options):
        bundle.assemble(self.candidate, self.output, COMMIT, self.dist, **options)

    def test_cli_reproducibility_whitelist_license_and_checksums(self):
        (self.candidate / "private.db").write_bytes(b"never distribute")
        (self.candidate / "state").symlink_to(self.root)
        original = (self.candidate / "SHA256SUMS").read_bytes()
        args = [
            sys.executable,
            "-IB",
            bundle.__file__,
            self.candidate,
            "--commit",
            COMMIT,
            "--dist",
            self.dist,
        ]
        for flags in ([], ["--verify"]):
            subprocess.run([*args, *flags], check=True, stdout=subprocess.PIPE)
        self.assertEqual((self.candidate / "SHA256SUMS").read_bytes(), original)
        self.save(include_reports=True)
        self.assemble()
        self.assemble(verify_only=True)
        self.assertEqual({path.name for path in self.output.iterdir()}, {bundle.ARCHIVE, bundle.OUTER})
        for name in (bundle.ARCHIVE, bundle.OUTER):
            self.assertEqual((self.output / name).stat().st_mode & 0o777, 0o600)
            self.assertEqual((self.output / name).read_bytes(), (self.candidate / name).read_bytes())
        subprocess.run(["sha256sum", "-c", bundle.OUTER], cwd=self.output, check=True, stdout=subprocess.PIPE)
        with tarfile.open(self.output / bundle.ARCHIVE) as archive:
            self.assertEqual(
                archive.getnames(),
                [
                    "codex-rc",
                    "package-info.json",
                    "build-evidence.json",
                    "component-inventory.json",
                    "notice-review.json",
                    "README.md",
                    "rust-rc.toml.example",
                    "rust-rc.service",
                    "SHA256SUMS",
                ],
            )
            bodies = {}
            for member in archive:
                self.assertTrue(member.isfile())
                self.assertEqual((member.uid, member.gid, member.mtime), (0, 0, 0))
                self.assertEqual(member.mode, 0o755 if member.name == "codex-rc" else 0o644)
                bodies[member.name] = archive.extractfile(member).read()
        checks = bodies.pop("SHA256SUMS")
        self.assertEqual(
            checks,
            b"".join(
                f"{hashlib.sha256(body).hexdigest()}  {name}\n".encode() for name, body in bodies.items()
            ),
        )
        for name in bundle.INPUTS + bundle.REPORTS:
            self.assertEqual(bodies[name], (self.candidate / name).read_bytes())
        for name in ("rust-rc.toml", "rust-rc.service"):
            self.assertEqual(
                bodies[name + (".example" if name.endswith(".toml") else "")],
                (bundle.ROOT / "examples" / name).read_bytes(),
            )
        guide = bodies["README.md"]
        self.assertTrue(guide.startswith((bundle.ROOT / "docs/rust-rc-linux.md").read_bytes()))
        self.assertIn((bundle.ROOT / "LICENSE").read_bytes(), guide)
        self.assertIn(b"Copyright (C) 2026 guohao", guide)
        self.assertIn(b"GPL-3.0-only", guide)
        self.assertIn(f"https://github.com/wanguo99/codex-rc/archive/{COMMIT}.tar.gz".encode(), guide)
        with self.assertRaises(FileExistsError):
            self.assemble()

    def test_rejects_invalid_source_architecture_or_evidence_before_publication(self):
        for report, field, bad in (
            (self.info, "arch", "aarch64"),
            (self.info, "os", "windows"),
            (self.info, "rustCommit", PREVIOUS),
            (self.info, "webCommit", PREVIOUS),
            (self.info, "schemaVersion", -1),
            (self.info, "exampleSha256", "1" * 64),
            (self.info, "frontendSha256", "0" * 64),
            (self.info, "updateKeySha256", "1" * 64),
            (self.evidence, "sourceCommit", PREVIOUS),
            (self.evidence, "trackedSourceModified", True),
            (self.evidence, "binarySha256", "0" * 64),
            (self.evidence, "profile", "build"),
            (self.inventory, "packageBytes", 0),
            (self.inventory, "embedded", {}),
            (self.inventory, "webCode", {}),
            (self.inventory, "previousAssets", {ENTRY: "shared"}),
            (self.inventory["rust"], "lockSha256", "0" * 64),
            (self.review, "commit", PREVIOUS),
            (self.review, "requiresManualReview", False),
            (self.review, "missingTexts", ["unknown"]),
            (self.review, "textsBySha256", {"x": "changed"}),
            (self.review, "components", {"rustc fixture": self.review["components"]["rustc fixture"]}),
        ):
            with self.subTest(field=field), patch.dict(report, {field: bad}):
                self.save()
                with self.assertRaises(ValueError):
                    self.assemble()
                self.assertFalse(self.output.exists())
        self.info["buildProfile"] = self.evidence["profile"] = "build"
        self.evidence["packageInfoSha256"] = bundle.sha(encoded(self.info))
        self.save()
        with self.assertRaisesRegex(ValueError, "Executable report"):
            self.assemble()

    def test_malformed_input_and_changed_binary(self):
        sums = self.candidate / "SHA256SUMS"
        original = sums.read_bytes()
        for invalid in (
            original * 2,
            original.splitlines()[0],
            original.replace(b"codex-rc", b"../codex-rc"),
        ):
            sums.write_bytes(invalid)
            with self.assertRaises(ValueError):
                self.assemble()
        sums.write_bytes(original)
        binary = bytearray(self.binary.read_bytes())
        binary[-1] ^= 1
        self.binary.write_bytes(binary)
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.assemble()
        binary[18:20] = b"\xb7\x00"
        self.binary.write_bytes(binary)
        with self.assertRaisesRegex(ValueError, "Linux x64"):
            self.assemble()
        self.assertFalse(self.output.exists())

    def test_probe_checks_identity_before_starting_the_service(self):
        with patch.object(probe, "service") as service:
            with self.assertRaisesRegex(ValueError, "Linux package"):
                probe.exercise(self.binary, self.dist, expected_commit=PREVIOUS)
            report = self.candidate / "package-info.json"
            report.write_bytes(encoded({**self.info, "commit": PREVIOUS}))
            with self.assertRaisesRegex(ValueError, "Packaged report"):
                probe.exercise(self.binary, self.dist, expected_commit=COMMIT)
            report.write_bytes(encoded(self.info))
            (self.dist / ENTRY).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "workbench"):
                probe.exercise(self.binary, self.dist, expected_commit=COMMIT)
            service.assert_not_called()

    def test_no_symlink_following_or_overwriting_and_cleanup_after_collision(self):
        self.output.mkdir()
        outer = self.output / bundle.OUTER
        outer.symlink_to(self.root / "absent")
        with self.assertRaises(FileExistsError):
            self.assemble()
        self.assertTrue(outer.is_symlink())
        outer.unlink()
        outer.write_bytes(b"another writer")
        stage = self.root / "scratch"
        stage.mkdir()
        for name in (bundle.ARCHIVE, bundle.OUTER):
            (stage / name).write_bytes(b"our data")
        with self.assertRaises(FileExistsError):
            bundle.publish(stage, self.output)
        self.assertEqual(list(self.output.iterdir()), [outer])
        self.assertEqual(outer.read_bytes(), b"another writer")
        outer.unlink()
        for name in (*bundle.INPUTS, *bundle.REPORTS, "SHA256SUMS"):
            item = self.candidate / name
            real = self.root / name
            item.rename(real)
            item.symlink_to(real)
            with self.assertRaisesRegex(ValueError, "regular input"):
                self.assemble()
            item.unlink()
            real.rename(item)
        (self.dist / "extras").symlink_to(self.root)
        with self.assertRaisesRegex(ValueError, "real directory"):
            self.assemble()
        self.assertEqual(list(self.output.iterdir()), [])

    def test_recheck_rejects_mutation_even_after_outer_checksum_replacement(self):
        self.assemble()
        archive = self.output / bundle.ARCHIVE
        raw = gzip.decompress(archive.read_bytes())
        self.assertIn(b"RestartSec=5s", raw)
        archive.write_bytes(gzip.compress(raw.replace(b"RestartSec=5s", b"RestartSec=1s"), mtime=0))
        with self.assertRaisesRegex(ValueError, "Archive digest"):
            self.assemble(verify_only=True)
        (self.output / bundle.OUTER).write_text(f"{bundle.digest(archive)}  {bundle.ARCHIVE}\n")
        with self.assertRaisesRegex(ValueError, "Changed archive"):
            self.assemble(verify_only=True)

    def test_update_requires_consistent_prior_assets(self):
        self.make_candidate(previous=True)
        with patch.dict(self.evidence, previousCommit="c" * 40):
            self.save()
            with self.assertRaisesRegex(ValueError, "prior source"):
                self.assemble()
        with patch.dict(self.inventory, previousAssets={ENTRY: "shared"}):
            self.save()
            with self.assertRaisesRegex(ValueError, "retention"):
                self.assemble()
        with patch.dict(self.inventory["frontend"]["previous"], indexSha256="0" * 64):
            self.save()
            with self.assertRaisesRegex(ValueError, "retention"):
                self.assemble()
        self.save()
        self.assemble()
        self.assemble(verify_only=True)

    def test_recheck_consumes_the_gzip_trailer_and_rejects_appended_payloads(self):
        self.assemble()
        archive = self.output / bundle.ARCHIVE
        original = archive.read_bytes()
        for invalid in (original[:-4], original + original):
            archive.write_bytes(invalid)
            (self.output / bundle.OUTER).write_text(f"{bundle.digest(archive)}  {bundle.ARCHIVE}\n")
            with self.assertRaises((EOFError, ValueError)):
                self.assemble(verify_only=True)

    def test_unexpected_member_or_link_never_extracted(self):
        self.assemble()
        archive = self.output / bundle.ARCHIVE
        with tarfile.open(archive) as original:
            data = {entry.name: original.extractfile(entry).read() for entry in original}
        for extra in (False, True):
            with tarfile.open(archive, "w:gz") as out:
                for name, body in data.items():
                    member = tarfile.TarInfo(name)
                    member.uname = member.gname = "root"
                    member.mode = 0o755 if name == "codex-rc" else 0o644
                    if not extra and name == "README.md":
                        member.type = tarfile.SYMTYPE
                        member.linkname = "../sentinel"
                    else:
                        member.size = len(body)
                    out.addfile(member, io.BytesIO(body))
                if extra:
                    out.addfile(tarfile.TarInfo("../sentinel"))
            (self.output / bundle.OUTER).write_text(f"{bundle.digest(archive)}  {bundle.ARCHIVE}\n")
            with self.assertRaisesRegex(ValueError, "archive member"):
                self.assemble(verify_only=True)
            self.assertFalse(os.path.lexists(self.root / "sentinel"))

    def test_template_unit_and_license_fail_closed(self):
        unit = (bundle.ROOT / "examples/rust-rc.service").read_bytes()
        bundle.check_service(unit)
        for before, after in (
            (b"RestartSec=5s", b"RestartSec=1s"),
            (b"Restart=on-failure", b"Restart=always"),
            (b"UMask=0077", b"UMask=0022"),
            (b"NoNewPrivileges=yes", b"NoNewPrivileges=no"),
            (b"After=network-online.target", b"After=network.target"),
            (b"codex-rc-rust -c", b"codex-rc -c"),
            (b"%h/.codex-rc-rust-test", b"%h/.codex-rc"),
            (b"[Service]", b"[Service]\nExecStartPre=/bin/true"),
        ):
            self.assertIn(before, unit)
            with self.assertRaises(ValueError):
                bundle.check_service(unit.replace(before, after))
        template = (bundle.ROOT / "examples/rust-rc.toml").read_bytes()
        with self.assertRaises(ValueError):
            bundle.check_template(
                template.replace(b"public_registration = false", b"public_registration = true")
            )
        (self.root / "LICENSE").write_bytes(b"truncated license")
        with self.assertRaisesRegex(ValueError, "GPLv3"):
            bundle.release_guide(self.root, COMMIT)


class Responses:
    """HTTPConnection fixture with no transport, redirects, TLS, or cookie state."""

    def __init__(self, files, change=None):
        self.files = files
        self.change = change
        self.requests = []

    def request(self, method, path, headers):
        self.requests.append((method, path, headers))

    def getresponse(self):
        _, path, incoming = self.requests[-1]
        headers = HTTPMessage()
        status, body = 404, b""
        if path in ("/api/v2/health/live", "/api/v2/health/ready", "/api/v2/deployment"):
            status = 200
            body = {
                "/api/v2/health/live": b'{"status":"ok"}',
                "/api/v2/health/ready": b'{"status":"ready"}',
                "/api/v2/deployment": b'{"apiVersion":2,"coreSessionsOnly":true}',
            }[path]
        elif path in ("/api/v2/targets", "/api/v2/events"):
            status = 401 if path.endswith("targets") else 403
        elif path in probe.SHELL or path in {"/" + ENTRY, "/" + OLD}:
            name = probe.SHELL.get(path, path[1:])
            enc = incoming["Accept-Encoding"]
            status = 200
            body = self.files[name + (".gz" if enc == "gzip" else "")]
            headers["Content-Type"] = {".js": "text/javascript", ".css": "text/css", ".html": "text/html"}[
                Path(name).suffix
            ]
            if enc != "identity":
                headers["Content-Encoding"] = enc
            if name.startswith("assets/"):
                headers["Cache-Control"] = "public, max-age=31536000, immutable"
                headers["Vary"] = "Accept-Encoding"
            else:
                headers["Cache-Control"] = "no-store"
        if self.change and self.change[0] == path:
            _, status, body, additions = self.change
            for key, value in additions.items():
                del headers[key]
                headers[key] = value
        return SimpleNamespace(status=status, getheader=headers.get, headers=headers, read=lambda n: body[:n])


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.files = {**SHELL, OLD: b".old{}", ENTRY + ".gz": gzip.compress(SHELL[ENTRY], mtime=0)}
        self.manifest = retention(self.files)
        self.files["portable-release.json"] = encoded(self.manifest)
        self.origins = ["https://127.0.0.1:12345", "https://localhost:12345"]

    def test_current_and_prior_resources_and_complete_unauthenticated_upgrade(self):
        prior, previous = bundle.retained(self.files, COMMIT)
        self.assertEqual((prior, previous), ({ENTRY: "shared", OLD: "retained"}, self.manifest))
        connection = Responses(self.files)
        self.assertEqual(probe.probe_origin(connection, self.origins[0], self.files), (2, 1))
        paths = [path for _, path, _ in connection.requests]
        self.assertTrue(
            {"/central/", "/sw.js", "/central/sw.js", "/" + OLD, "/" + ENTRY + ".gz"} <= set(paths)
        )
        self.assertEqual(paths.count("/" + ENTRY), 2)
        for method, _, headers in connection.requests:
            self.assertEqual(method, "GET")
            self.assertFalse({"Cookie", "Authorization"}.intersection(headers))
        _, path, headers = connection.requests[-1]
        self.assertEqual(path, "/api/v2/events")
        self.assertEqual(headers["Origin"], self.origins[0])
        self.assertEqual(headers["Upgrade"], "websocket")
        self.assertEqual(headers["Sec-WebSocket-Version"], "13")
        self.assertEqual(len(base64.b64decode(headers["Sec-WebSocket-Key"], validate=True)), 16)

    def test_rejects_missing_modified_or_duplicate_old_assets(self):
        for bad in (
            {"previousCommit": COMMIT},
            {"currentIndexSha256": "0" * 64},
            {"shared": self.manifest["retained"]},
            {"shared": [], "retained": []},
            {"assetHistory": [["foreign-12345678.js"]]},
        ):
            with patch.dict(self.files, {"portable-release.json": encoded({**self.manifest, **bad})}):
                with self.assertRaises(ValueError):
                    bundle.retained(self.files, COMMIT)
        for value in (b"changed", None):
            files = dict(self.files)
            if value is None:
                del files[OLD]
            else:
                files[OLD] = value
            with self.assertRaises(ValueError):
                bundle.retained(files, COMMIT)

    def test_rejects_anonymous_boundary_and_resource_regressions(self):
        for change in (
            ("/api/v2/health/ready", 200, b'{"status":"starting"}', {}),
            ("/api/v2/targets", 200, b"[]", {}),
            ("/api/v2/targets", 401, b"", {"Set-Cookie": "synthetic=1"}),
            ("/api/v1/threads", 401, b"", {}),
            ("/api/v2/events", 101, b"", {}),
            ("/api/v2/events", 400, b"", {}),
            ("/central/", 302, b"", {}),
            ("/sw.js", 200, b"old", {}),
            ("/portable-release.json", 200, b"{}", {}),
            ("/" + ENTRY, 200, SHELL[ENTRY], {"Cache-Control": "no-store"}),
            ("/" + ENTRY + ".gz", 200, b"", {}),
            ("/" + OLD, 404, b"", {}),
            ("/" + OLD, 200, b".new{}", {}),
            ("/" + OLD, 200, self.files[OLD], {"Content-Type": "text/html"}),
        ):
            with self.subTest(path=change[0], status=change[1]), self.assertRaises(ValueError):
                probe.probe_origin(Responses(self.files, change), self.origins[0], self.files)

    def test_all_and_only_private_origins_are_checked(self):
        for origins in ([], self.origins * 2, ["http://127.0.0.1:12345"], ["https://localhost:12346"]):
            with self.assertRaisesRegex(ValueError, "origins"):
                probe.verify_service(origins, 12345, "unused", self.files)
        with (
            patch.object(probe.ssl, "create_default_context") as tls,
            patch.object(probe, "HTTPSConnection") as connect,
            patch.object(probe, "probe_origin", side_effect=[(2, 1), ValueError("second origin")]) as check,
        ):
            with self.assertRaisesRegex(ValueError, "second origin"):
                probe.verify_service(self.origins, 12345, "fixture.crt", self.files)
            tls.assert_called_once_with(cafile="fixture.crt")
            self.assertEqual([call.args[0] for call in connect.call_args_list], ["127.0.0.1", "localhost"])
            self.assertEqual([call.args[1] for call in check.call_args_list], self.origins)
            self.assertEqual(connect.return_value.close.call_count, 2)


if __name__ == "__main__":
    unittest.main()
