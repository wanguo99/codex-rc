"""INT-015. Synthetic C/D receipts, without executing any candidate or invoking Docker."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from build.artifacts import manifest
from rust_build_source import digest, matrix_package, validate, validate_predecessor
from rust_soak_evidence import build_context, require_source

RUST = "a" * 40
WEB = "b" * 40
OTHER = "c" * 40


class MatrixSourceTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.binary = root / "codex-rc"
        self.binary.write_bytes(b"simulated binary")
        self.dist = root / "dist"
        (self.dist / "assets").mkdir(parents=True)
        for name in ("index.html", "sw.js", "assets/app.js"):
            (self.dist / name).write_text(name)
        self.report = root / "package-info.json"
        self.record = root / "build-evidence.json"
        self.info = dict(
            commit=RUST,
            rustCommit=RUST,
            webCommit=WEB,
            buildProfile="build",
            os="linux",
            arch="x86_64",
            apiVersion=2,
            coreSessionsOnly=True,
            sqliteVersion="3.51.1",
            frontendSha256=manifest(self.dist)["sha256"],
            frontendFiles=3,
            exampleSha256="1" * 64,
            updateKeySha256="2" * 64,
        )
        self.report.write_text(json.dumps(self.info))
        self.evidence = self.fixture("frontend")

    def fixture(self, name):
        backend = dict(path="rust", commit=RUST, digest="3" * 64, tree="4" * 40)
        frontend = dict(path=name, commit=WEB, digest="5" * 64, tree="6" * 40)
        profile = "origin-frontend" if name == "frontend" else name
        return dict(
            profile="config-rust-backend-" + profile,
            sourceCommit=RUST,
            webCommit=WEB,
            dirty=True,
            buildProfile="build",
            binaryBytes=self.binary.stat().st_size,
            binarySha256=digest(self.binary),
            packageInfoSha256=digest(self.report),
            frontendSha256=self.info["frontendSha256"],
            sources={"rust-backend": backend, name: frontend},
            backend=backend,
            frontend=frontend,
        )

    def pins(self, evidence=None):
        self.record.write_text(json.dumps(self.evidence if evidence is None else evidence))
        return RUST, WEB, digest(self.record)

    def test_verified_c_and_d_and_unchanged_single_source_gates(self):
        for frontend in ("frontend", "rust-frontend"):
            evidence = self.fixture(frontend)
            pins = self.pins(evidence)
            self.assertEqual(matrix_package(self.binary, self.dist, pins), self.info)
            with self.assertRaises(ValueError):
                validate_predecessor(self.info, evidence)
        with self.assertRaises(ValueError):
            validate(self.info, RUST, "build")
        validate(self.info | {"webCommit": RUST}, RUST, "build")

    def test_wrong_pins_or_substituted_receipt(self):
        _, _, sha = self.pins()
        for pins in ((OTHER, WEB, sha), (RUST, OTHER, sha), (RUST, WEB, "0" * 64)):
            with self.subTest(pins=pins), self.assertRaises(ValueError):
                matrix_package(self.binary, self.dist, pins)
        self.record.write_text(self.record.read_text() + "\n")
        with self.assertRaises(ValueError):
            matrix_package(self.binary, self.dist, (RUST, WEB, sha))

    def test_inconsistent_pinned_receipts(self):
        for key, wrong in (
            ("sourceCommit", OTHER),
            ("webCommit", OTHER),
            ("binarySha256", "0" * 64),
            ("packageInfoSha256", "0" * 64),
            ("frontendSha256", "0" * 64),
            ("buildProfile", "package"),
            ("profile", "config-rust-backend-rust-frontend"),
            ("trackedSourceModified", True),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                matrix_package(self.binary, self.dist, self.pins(self.evidence | {key: wrong}))
        for name in ("frontend", "rust-backend"):
            faulty = deepcopy(self.evidence)
            faulty["sources"][name]["commit"] = OTHER
            with self.assertRaises(ValueError):
                matrix_package(self.binary, self.dist, self.pins(faulty))

    def test_changed_program_report_or_dist(self):
        pins = self.pins()
        for path in (self.binary, self.report, self.dist / "assets/app.js"):
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.subTest(name=path.name), self.assertRaises(ValueError):
                matrix_package(self.binary, self.dist, pins)
            path.write_bytes(original)
        self.report.write_text(json.dumps(self.info | {"frontendFiles": 2}))
        with self.assertRaises(ValueError):
            matrix_package(self.binary, self.dist, self.pins(self.fixture("frontend")))

    def test_full_runtime_report_including_non_identity_fields(self):
        pins = self.pins()
        with patch("rust_soak_evidence.subprocess.run") as command:
            command.return_value = subprocess.CompletedProcess([], 0, self.report.read_bytes())
            build = build_context(self.binary, self.dist, matrix_source=pins)
            self.assertEqual(build["package"], self.info)
            with self.assertRaises(ValueError):
                require_source(build)  # Formal soak admission stays single-source.
            command.return_value = subprocess.CompletedProcess([], 0, json.dumps(self.info | {"extra": True}))
            with self.assertRaisesRegex(ValueError, "differs"):
                build_context(self.binary, self.dist, matrix_source=pins)


if __name__ == "__main__":
    unittest.main()
