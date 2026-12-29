"""Exercise both entry points with private fixtures. No Docker or release is needed."""

from contextlib import chdir
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import frontend_artifacts as assets

ROOT = Path(__file__).resolve().parents[2]


class BuildSelection(unittest.TestCase):
    def setUp(self):
        self.lab = Path(self.enterContext(TemporaryDirectory()))
        for file in ("Makefile", "scripts/build-selection.sh", "scripts/container-build.sh"):
            (self.lab / file).parent.mkdir(exist_ok=True)
            shutil.copy(ROOT / file, self.lab / file)
        for file in ("package.json", "package-lock.json", "index.html", "src/main.ts"):
            for web in assets.WEB.values():
                path = self.lab / web / file
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("fixture")
        (self.lab / "backend/codex_rc").mkdir(parents=True)
        (self.lab / "backend/codex_rc/__init__.py").touch()
        (self.lab / "requirements.lock").touch()
        (self.lab / "scripts/build-image.sh").write_text("touch unexpected-builder\nexit 88\n")
        for cmd in (
            ["init", "-q"],
            ["add", "."],
            ["-c", "user.name=Fixture", "-c", "user.email=build@example.invalid", "commit", "-qm", "fixture"],
        ):
            self.command("git", *cmd)
        self.sha = self.command("git", "rev-parse", "HEAD")

    def command(self, *args, reject=None, **env):
        result = subprocess.run(
            args,
            cwd=self.lab,
            text=True,
            capture_output=True,
            env={"PATH": os.environ["PATH"], "HOME": str(self.lab), **env},
        )
        if reject:
            self.assertNotEqual(result.returncode, 0, args)
            self.assertIn(reject, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def select(self, *args, **kwargs):
        return self.command("bash", "scripts/build-selection.sh", *args, **kwargs)

    def test_defaults_and_explicit_output_paths(self):
        root = self.lab / ".local/artifacts" / self.sha
        for mode in ("test", "build", "package", "update"):
            with self.subTest(mode=mode):
                self.assertEqual(self.select(mode), f"{mode} origin-origin frontend {root}/{mode}")
                for web, directory in assets.WEB.items():
                    group = f"{web}-origin"
                    expected = f"{mode} {group} {directory} {root}/{group}/{mode}"
                    self.assertEqual(self.select(mode, f"--frontend={web}"), expected)
                    self.assertEqual(self.select(mode, "--backend=origin", f"--frontend={web}"), expected)
                self.assertEqual(
                    self.select(mode, "--backend=origin"),
                    f"{mode} origin-origin frontend {root}/origin-origin/{mode}",
                )
                self.assertEqual(
                    self.select(mode, "--frontend=rust", OUT="custom output"),
                    f"{mode} rust-origin rust-frontend custom output",
                )

    def test_bad_selectors_stop_before_build(self):
        for args in (
            [],
            ["other"],
            ["build", "--frontend="],
            ["build", "--backend=Origin"],
            ["build", "--unknown=rust"],
            ["build", "--frontend", "rust"],
            ["test", "package"],
            ["package", "--frontend=origin", "--frontend=rust"],
            ["update", "--backend=origin", "--backend=origin"],
        ):
            with self.subTest(args=args):
                self.command(
                    "bash",
                    "scripts/container-build.sh",
                    *args,
                    reject="Duplicate" if len(args) > 2 and "=" in args[-1] else "Expected",
                    PREPARE_BUILDER="1",
                )
        for value in ("", "not-a-web", "rust --backend=origin"):
            self.command("make", "build", f"FRONTEND={value}", reject="Expected")
        self.command("make", "package", "BACKEND=rust", reject="Missing rust-backend")
        self.assertFalse((self.lab / "unexpected-builder").exists())

    def test_make_forwards_each_explicit_value(self):
        (self.lab / "scripts/container-build.sh").write_text('printf "[%s]" "$@"\n')
        for mode in ("test", "build", "package", "update"):
            self.assertEqual(self.command("make", mode), f"[{mode}]")
            self.assertEqual(self.command("make", mode, "FRONTEND=rust"), f"[{mode}][--frontend=rust]")
            self.assertEqual(self.command("make", mode, "BACKEND=rust"), f"[{mode}][--backend=rust]")
            self.assertEqual(
                self.command("make", mode, "BACKEND=origin", "FRONTEND=rust"),
                f"[{mode}][--frontend=rust][--backend=origin]",
            )

    def test_absent_lock_and_unavailable_backends_never_fall_back(self):
        for web in assets.WEB:
            self.select("build", "--backend=rust", f"--frontend={web}", reject="Missing rust-backend")
        (self.lab / "rust-backend").mkdir()
        for file in ("Cargo.toml", "Cargo.lock"):
            (self.lab / "rust-backend" / file).touch()
        self.select("package", "--backend=rust", reject="no Rust server builder")
        (self.lab / "rust-frontend/package-lock.json").unlink()
        self.select("build", "--frontend=rust", reject="Missing committed")
        self.select("build")

    def test_collisions_and_dirty_checkouts(self):
        (self.lab / "output").mkdir()
        (self.lab / "broken").symlink_to("unknown")
        for target in ("output", "broken"):
            self.select("build", "--frontend=rust", OUT=target, reject="already exists")
        (self.lab / "rust-frontend/package-lock.json").write_text("different")
        self.command(
            "bash", "scripts/container-build.sh", "build", "--frontend=rust", reject="Commit tracked"
        )


class AssetAssembly(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(TemporaryDirectory())))
        self.root = Path("rust-frontend/dist")
        self.raw = self.root / "assets/entry.js"
        self.raw.parent.mkdir(parents=True)
        self.raw.write_bytes(b"new")
        (self.root / "assets/entry.js.gz").write_bytes(gzip.compress(b"new"))
        (self.root / "index.html").write_text('<script src="/assets/entry.js"></script>')
        for name in ("manifest.webmanifest", "sw.js"):
            (self.root / name).write_bytes(b"fixture")
        self.report = Path("selection.json")
        self.target = Path("frontend/dist")

    @patch.object(assets, "sources", return_value={"group": "rust-origin"})
    def test_private_assembly_and_swapped_bytes(self, _source):
        assets.stage("rust", "build", self.report)
        data = json.loads(self.report.read_bytes())
        self.assertEqual(data["manifestSha256"], assets.fingerprint(assets.manifest(self.target)))
        (self.target / "index.html").write_text('<script src="/assets/entry.js"></script>old')
        with self.assertRaisesRegex(ValueError, "Resource mismatch"):
            assets.verify_files(data["files"], assets.manifest(self.target))
        self.assertEqual(data["files"], assets.manifest(self.root))
        with self.assertRaisesRegex(ValueError, "Existing original"):
            assets.stage("rust", "build", Path("next.json"))

    def test_damaged_compressed_file_or_link(self):
        self.raw.write_bytes(b"old")
        with self.assertRaises(subprocess.CalledProcessError):
            assets.manifest(self.root)
        self.raw.unlink()
        self.raw.symlink_to("../sw.js")
        with self.assertRaisesRegex(ValueError, "Linked resource"):
            assets.manifest(self.root)

    def test_missing_entry_is_rejected(self):
        self.raw.unlink()
        with self.assertRaisesRegex(ValueError, "Broken HTML"):
            assets.manifest(self.root)


if __name__ == "__main__":
    unittest.main()
