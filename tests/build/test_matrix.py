"""Synthetic negative cases for the frozen matrix and cross-profile evidence rules."""

import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import prepare_matrix as prepare
from verify_matrix import compare, expect, verify, verify_cache

from scripts.build import testing
from scripts.build.common import read, write


class MatrixTests(unittest.TestCase):
    def test_cache_evidence_distinguishes_web_variants_and_includes_budget_graph(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "bundle"
            web = root / "web"
            (bundle / "dist").mkdir(parents=True)
            web.mkdir()
            files = {}
            for variant in ("frontend", "rust-frontend"):
                names = ["assets-manifest.json", "budget-report.json", "dependency-report.json"]
                if variant == "rust-frontend":
                    names.append("budget-graph.json")
                for name in names:
                    for directory in (bundle, web):
                        write(directory / name, {})
                    files[name] = prepare.digest(bundle / name)
                write(root / "proof.json", {"key": "key", "files": files})
                verify_cache(root, web, variant, "key")
                wrong = "frontend" if variant == "rust-frontend" else "rust-frontend"
                with self.assertRaisesRegex(ValueError, "member"):
                    verify_cache(root, web, wrong, "key")
            write(web / "budget-graph.json", {"altered": True})
            with self.assertRaisesRegex(ValueError, "report changed"):
                verify_cache(root, web, "rust-frontend", "key")

    def test_explicit_pins_are_complete_and_cannot_change_default_or_initial_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sources.json"
            original = prepare.PINS.copy()
            review = prepare.ROOT / "tests/build/pins/fe13.7-p6-06.json"
            selected = prepare.read_pins(review)
            self.assertNotEqual(selected, original)
            self.assertEqual(prepare.mapping(False, selected), (selected, prepare.SOURCES))
            self.assertEqual(prepare.mapping(False, prepare.read_pins(None))[0], original)
            write(
                Path(tmp) / "versions.json",
                dict(freeze="refresh", branches={k: dict(commit=v) for k, v in selected.items()}),
            )
            with self.assertRaisesRegex(ValueError, "Wrong branch commits"):
                verify(Path(tmp))
            with self.assertRaisesRegex(ValueError, "layout"):
                prepare.mapping(True, selected)
            for invalid in (
                {},
                [],
                {**selected, "unexpected": "a" * 40},
                *(selected | {"main": ref} for ref in (None, "main", "a" * 39, "B" * 40, "--help")),
            ):
                write(path, invalid)
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    prepare.read_pins(path)
            path.write_text('{"main":"a","main":"b"}')
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                prepare.read_pins(path)

    def test_revision_and_directory_move_together(self):
        initial, before = prepare.mapping(True)
        current, after = prepare.mapping(False)
        name = "rust-frontend"
        self.assertEqual(before[name][1], "frontend")
        self.assertEqual(after[name][1], "rust-frontend")
        self.assertNotEqual(initial[before[name][0]], current[after[name][0]])
        self.assertEqual(before["rust-backend"], after["rust-backend"])
        self.assertEqual(initial["main"], current["main"])
        self.assertNotIn("scripts/frontend_artifacts.py", prepare.fixture_paths(True)["frontend"])
        self.assertIn("scripts/frontend_artifacts.py", prepare.fixture_paths(False)["frontend"])

    def test_backend_support_files_follow_the_selected_revision(self):
        initial = set(prepare.fixture_paths(True)["backend"])
        current = set(prepare.fixture_paths(False)["backend"])
        self.assertTrue(
            {
                "scripts/container-job.sh",
                "scripts/verify-rust-quality.sh",
                "scripts/rust_scratch.sh",
                "scripts/test_rust_quality.py",
                "examples/rust-rc.toml",
            }
            <= initial
        )
        self.assertTrue(initial <= current)
        self.assertEqual(
            current - initial,
            {
                "docs/rust-rc-linux.md",
                "examples/rust-rc.service",
                "scripts/rust_linux_candidate.py",
                "scripts/test_rust_release_probe.py",
            },
        )
        self.assertFalse(
            current.intersection(
                {
                    "scripts/container-build-rust.sh",
                    "scripts/audit-dependencies.py",
                    "scripts/github-release.pub",
                    "LICENSE",
                }
            )
        )

    def test_reviewed_browser_fixtures_only_apply_to_pinned_original_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            task = SimpleNamespace(src=work / "src", frontend="frontend", data={"sources": {}})
            task.data["sources"]["frontend"] = {"commit": testing.LEGACY_WEB}
            tests = task.src / "frontend/tests/workspace"
            tests.mkdir(parents=True)
            support = work / "result/accessibility-fixture.json"
            originals = {name: name.encode() for name in testing.FOCUS_ASSERTIONS}
            new = b"reviewed test"
            expected = hashlib.sha256(new).hexdigest()
            fixes = {k: (hashlib.sha256(v).hexdigest(), expected) for k, v in originals.items()}
            for name, body in originals.items():
                (tests / name).write_bytes(body)
            with patch.object(testing, "FOCUS_ASSERTIONS", fixes), patch.object(testing, "git") as show:
                testing.accessibility_fixture(task, work)
                write(task.src / "versions.json", {"framework": {"commit": "b" * 40}})
                task.frontend = "rust-frontend"
                testing.accessibility_fixture(task, work)
                task.frontend = "frontend"
                task.data["sources"]["frontend"]["commit"] = "c" * 40
                testing.accessibility_fixture(task, work)
                show.assert_not_called()
                task.data["sources"]["frontend"]["commit"] = testing.LEGACY_WEB
                show.return_value = b"unreviewed"
                with self.assertRaisesRegex(ValueError, "Unexpected accessibility"):
                    testing.accessibility_fixture(task, work)
                self.assertFalse(support.exists())
                self.assertTrue(all((tests / k).read_bytes() == v for k, v in originals.items()))
                show.return_value = new
                testing.accessibility_fixture(task, work)
                self.assertEqual(len(read(support)["files"]), 2)
                self.assertTrue(all((tests / name).read_bytes() == new for name in originals))
                show.reset_mock()
                testing.accessibility_fixture(task, work)
                show.assert_not_called()

    def test_new_directory_and_safe_git_members(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, "new"):
                prepare.prepare(root)
            for name, kind in (
                ("../outside", tarfile.REGTYPE),
                ("file", tarfile.SYMTYPE),
                (".git/config", tarfile.REGTYPE),
                ("node_modules/private", tarfile.REGTYPE),
                ("token.key", tarfile.REGTYPE),
            ):
                archive = io.BytesIO()
                with tarfile.open(fileobj=archive, mode="w") as tar:
                    member = tarfile.TarInfo(name)
                    member.type = kind
                    tar.addfile(member)
                with (
                    self.subTest(member=name),
                    patch.object(prepare, "git", return_value=archive.getvalue()),
                    self.assertRaises(ValueError),
                ):
                    prepare.extract(root, "fixed", root / "dest")
            self.assertFalse((root / "dest").exists())

    def test_input_allowlist_includes_only_pinned_files(self):
        version = dict(
            framework=dict(commit="base"),
            sources={"rust-backend": {"commit": "backend"}},
            fixtures={"backend": {"scripts/tool.py": "blob"}},
        )
        files = {"integration/sources/backend/scripts/tool.py": ("sha", False)}
        for profile in list(prepare.PROFILES.values())[1:]:
            for path in ("tests/build/profiles", "configs/build"):
                files[f"{path}/{profile}.toml"] = ("sha", False)

        def fake_git(root, action, *args):
            if action == "hash-object":
                return b"blob\n" * (len(args) - 2)
            names = [p for p in files if p.startswith("tests/")] if args[1] == "base" else ["scripts/tool.py"]
            return b"".join(b"100644 blob blob\t" + p.encode() + b"\0" for p in names)

        with patch.object(prepare, "git", side_effect=fake_git):
            prepare.layout(None, version, files)
            with self.assertRaisesRegex(ValueError, "Unexpected"):
                prepare.layout(None, version, files | {"integration/sources/other.py": ("sha", False)})
            with self.assertRaisesRegex(ValueError, "Changed"):
                prepare.layout(
                    None, version, files | {"integration/sources/backend/scripts/tool.py": ("sha", True)}
                )

    def test_partial_or_inconsistent_runs(self):
        def records():
            return {
                group: dict(
                    run=group,
                    binarySha256=group,
                    baseImage="python",
                    image="rust" if group in "CD" else "python",
                    frontendSha256=web,
                    frontendFiles=2,
                    cacheKey=web,
                    cacheHit=group in "CD",
                )
                for group, web in zip("ABCD", "1212", strict=True)
            }

        compare(records())
        with self.assertRaisesRegex(ValueError, "Missing"):
            compare({"A": records()["A"]})
        for field, value in [
            ("cacheHit", False),
            ("cacheHit", 1),
            ("cacheKey", "1"),
            ("frontendSha256", "1"),
            ("run", "C"),
            ("binarySha256", "A"),
            ("image", "other rust"),
            ("baseImage", "other base"),
        ]:
            group = records()
            group["D"][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                compare(group)
        for stale in (dict(snapshot="y"), dict(profile="B"), dict(status="failed"), dict(dirty=1)):
            fields = dict(snapshot="x", profile="A", status="verified", dirty=True)
            with self.assertRaisesRegex(ValueError, "mismatch"):
                expect(fields | stale, **fields)
