"""Check all four shipped profiles with the selector and Devtool in a private checkout."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[2]
A = "config-origin-backend-origin-frontend"
B = "config-origin-backend-rust-frontend"
C = "config-rust-backend-origin-frontend"
D = "config-rust-backend-rust-frontend"
MATRIX = (
    ("origin", "origin", A),
    ("origin", "rust", B),
    ("rust", "origin", C),
    ("rust", "rust", D),
)


class BuildSelection(unittest.TestCase):
    def setUp(self):
        self.lab = Path(self.enterContext(TemporaryDirectory(prefix="FE13 build ")))
        for file in (
            "devtool",
            "devtool.sha256",
            "scripts/build-selection.sh",
            "scripts/binary-release.py",
            "configs/build/build-baseline.toml",
            *(f"configs/build/{profile}.toml" for _, _, profile in MATRIX),
            *(path.relative_to(ROOT) for path in (ROOT / "scripts/build").glob("*.py")),
        ):
            (self.lab / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / file, self.lab / file)
        if (ROOT / "versions.json").is_file():
            # A pinned replay overlays its Rust profiles for rust-backend/.
            # This fixture exercises the four committed profiles with rust/.
            for profile in (C, D):
                path = f"configs/build/{profile}.toml"
                (self.lab / path).write_bytes(
                    subprocess.check_output(["git", "show", f"HEAD:{path}"], cwd=ROOT)
                )
        for file in (
            "requirements.lock",
            "requirements-dev.txt",
            "requirements-test.txt",
            "requirements-package-probe.txt",
            "backend/codex_rc/__init__.py",
            "rust/Cargo.toml",
            "rust/Cargo.lock",
            "docs/api-v2.json",
            "docs/events-v2.json",
            *(
                f"{web}/{path}"
                for web in ("frontend", "rust-frontend")
                for path in ("package.json", "package-lock.json", "index.html", "src/main.ts")
            ),
        ):
            path = self.lab / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(file)
        (self.lab / ".gitignore").write_text("output/\n.local/\n")
        for cmd in (
            ["init", "-q", "--template="],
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
            timeout=60,
        )
        if reject is not None:
            self.assertNotEqual(result.returncode, 0, args)
            self.assertIn(reject, result.stderr + result.stdout)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def select(self, *args, **kwargs):
        return self.command("bash", "scripts/build-selection.sh", *args, **kwargs)

    def inputs(self, profile):
        return json.loads((self.lab / "output" / profile / "build/check/inputs.json").read_bytes())

    def test_defaults_and_explicit_output_paths(self):
        self.assertEqual(self.select(), A)
        for server, web, expected in MATRIX:
            directory = "rust-frontend" if web == "rust" else "frontend"
            backend = "rust-backend" if server == "rust" else "backend"
            backend_dir = "rust" if server == "rust" else "backend"
            profile = self.select(f"--frontend={web}", f"--backend={server}")
            self.assertEqual(profile, expected)
            self.assertEqual(self.select(f"--backend={server}", f"--frontend={web}"), expected)
            if server == "origin":
                self.assertEqual(self.select(f"--frontend={web}"), expected)
            if web == "origin":
                self.assertEqual(self.select(f"--backend={server}"), expected)
            self.command("./devtool", "build", "check", "-b", profile)
            info = self.inputs(profile)
            self.assertFalse(info["dirty"])
            self.assertEqual(info["commit"], self.sha)
            self.assertEqual(info["profile"], expected)
            self.assertEqual(set(info["sources"]), {directory, backend})
            self.assertEqual(info["backendDirectory"], backend_dir)
            self.assertEqual(info["sources"][backend]["path"], backend_dir)
            self.assertEqual(info["sources"][directory]["path"], directory)
            lock = f"{directory}/package-lock.json"
            self.assertEqual(info["locks"][lock], hashlib.sha256(lock.encode()).hexdigest())
            if server == "rust":
                self.assertEqual(
                    info["locks"]["rust-backend/Cargo.lock"], hashlib.sha256(b"rust/Cargo.lock").hexdigest()
                )
            else:
                self.assertNotIn("rust-backend/Cargo.lock", info["locks"])
        self.assertEqual(len({self.inputs(p)["run"] for _, _, p in MATRIX}), 4)
        self.assertEqual(len({self.inputs(p)["snapshot"] for _, _, p in MATRIX}), 1)

    def test_bad_selectors_stop_before_build(self):
        for args in (
            ["other"],
            ["--frontend="],
            ["--backend=Origin"],
            ["--unknown=rust"],
            ["--frontend", "rust"],
            ["test", "package"],
            ["--frontend=rust --backend=origin"],
            ["--frontend=origin", "--frontend=rust"],
            ["--backend=origin", "--backend=origin"],
        ):
            with self.subTest(args=args):
                self.select(*args, reject="Duplicate" if len(args) == 2 and "=" in args[-1] else "Expected")
        self.assertFalse((self.lab / "output").exists())
        self.assertFalse((self.lab / ".local").exists())

    def test_explicit_value_selects_all_tasks_without_changing_defaults(self):
        self.command("./devtool", "build", "check", reject="")
        self.command("./devtool", "config", "set", "-b", A)
        for server, web, profile in MATRIX:
            selected = self.select(f"--frontend={web}", f"--backend={server}")
            listing = self.command("./devtool", "list", "build", "-b", selected)
            self.assertIn(profile, listing)
            # Devtool lists the default task's dependencies individually.
            tasks = tomllib.loads((self.lab / "configs/build/build-baseline.toml").read_text())["tasks"]
            self.assertEqual(tasks["all"]["dependencies"], ["backend"])
            for task in ("test", "frontend", "backend", "package", "update"):
                self.assertIn(task, listing)
        self.command("./devtool", "build", "check", "-b", B)
        self.command("./devtool", "build", "check")
        self.assertEqual(self.inputs(A)["profile"], A)
        self.assertEqual(self.inputs(B)["profile"], B)
        self.assertIn(A, self.command("./devtool", "config", "show"))

    def test_absent_lock_and_unavailable_backends_never_fall_back(self):
        (self.lab / "rust/Cargo.lock").unlink()
        for web in ("origin", "rust"):
            self.select("--backend=rust", f"--frontend={web}", reject="rust/Cargo.lock")
        (self.lab / "rust/Cargo.toml").unlink()
        for web in ("origin", "rust"):
            self.select("--backend=rust", f"--frontend={web}", reject="rust/Cargo.toml")
            self.command(
                "./devtool",
                "build",
                "check",
                "-b",
                f"config-rust-backend-{web}-frontend",
                reject="Missing selected source: rust",
            )
        (self.lab / "rust-frontend/package-lock.json").unlink()
        self.select("--frontend=rust", reject="Missing committed")
        self.command("./devtool", "build", "check", "-b", B, reject="rust-frontend/package-lock.json")
        self.assertEqual(self.select(), A)
        self.command("./devtool", "build", "check", "-b", A)

    def test_rust_profiles_require_their_own_config_and_inherited_config(self):
        files = self.lab / "configs/build"
        (files / f"{C}.toml").unlink()
        for web in ("origin", "rust"):
            self.select("--backend=rust", f"--frontend={web}", reject=f"configs/build/{C}.toml")
            self.command("./devtool", "list", "build", "-b", f"config-rust-backend-{web}-frontend", reject="")
        self.assertEqual(self.select("--frontend=rust"), B)

    def test_rust_source_ambiguity_is_not_a_directory_fallback(self):
        (self.lab / "rust-backend").mkdir()
        self.select("--backend=rust", reject="Ambiguous Rust sources")
        self.assertEqual(self.select("--frontend=rust"), B)
        (self.lab / "rust-backend").rmdir()
        (self.lab / "rust").rename(self.lab / "rust-backend")
        self.select("--backend=rust", reject="rust/Cargo.toml")
        (self.lab / "versions.json").write_text("{}")
        self.select("--backend=rust", reject="rust-backend/Cargo.toml")

    def test_collisions_and_dirty_checkouts(self):
        (self.lab / ".local").mkdir()
        (self.lab / ".local/broken").symlink_to("unknown")
        for target in (".local", ".local/broken"):
            self.command("./devtool", "build", "check-package", "-b", B, OUT=target, reject="OUT must be")
        (self.lab / "rust-frontend/package-lock.json").write_text("different")
        self.command("./devtool", "build", "check", "-b", B)
        info = self.inputs(B)
        self.assertTrue(info["dirty"])
        self.assertEqual(
            info["locks"]["rust-frontend/package-lock.json"], hashlib.sha256(b"different").hexdigest()
        )
        for task in ("check-package", "check-update"):
            self.command("./devtool", "build", task, "-b", B, reject="clean, committed checkout")
