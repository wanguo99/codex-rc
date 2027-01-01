"""BASE-02. Check the shipped A/C profiles without invoking Devtool, Git or Docker."""

import os
from pathlib import Path
import sys
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/build"
A = "config-origin-backend-origin-frontend.toml"
C = "config-rust-backend-origin-frontend.toml"

with patch.object(sys, "path", [str(ROOT), str(ROOT / "tests/build"), *sys.path]):
    import prepare_matrix
    from scripts.build.common import Task


def load(path):
    with path.open("rb") as stream:
        return tomllib.load(stream)


def selection(profile, origin, overrides):
    """Feed the two profile selectors to the same Task constructor used by check."""
    parameters = origin["parameters"] | overrides.get("parameters", {})
    output = ROOT / "output" / Path(profile).stem
    env = {
        "SOURCE_DIR": str(ROOT),
        "BUILD_DIR": str(output / "build/check"),
        "DEVTOOL_OUTPUT_ROOT": str(output),
        "DEVTOOL_CONFIG": str(CONFIG / profile),
    }
    for name in ("RC_FRONTEND", "RC_BACKEND"):
        selector = origin["env"][name]
        choices = selector["choices"] | overrides.get("env", {}).get(name, {}).get("choices", {})
        env[name] = choices[parameters[selector["select"]]]
    with patch.dict(os.environ, env):
        return Task()


class RustDevtoolProfile(unittest.TestCase):
    def test_branch_profiles_keep_the_original_web(self):
        self.assertEqual({p.name for p in CONFIG.glob("config-*.toml")}, {A, C})
        origin = load(CONFIG / A)
        self.assertEqual(origin["include"], "build-baseline.toml")
        self.assertEqual(origin["parameters"], {"backend": "origin", "frontend": "origin"})
        self.assertNotIn("tasks", origin)
        branch = load(CONFIG / C)
        self.assertEqual(
            branch,
            {
                "include": A,
                "parameters": {"backend": "rust"},
                "env": {"RC_BACKEND": {"choices": {"rust": "rust"}}},
            },
        )
        python = selection(A, origin, {})
        rust = selection(C, origin, branch)
        self.assertEqual((python.frontend, python.backend_dir, python.rust), ("frontend", "backend", False))
        self.assertEqual(
            (rust.frontend, rust.backend_dir, rust.backend), ("frontend", "rust", "rust-backend")
        )
        self.assertTrue(rust.rust)

    def test_branch_has_one_rust_root(self):
        for name in ("Cargo.toml", "Cargo.lock", "src/main.rs"):
            self.assertTrue((ROOT / "rust" / name).is_file(), name)
        self.assertFalse(os.path.lexists(ROOT / "rust-backend"), "Ambiguous Rust sources")
        self.assertFalse(os.path.lexists(ROOT / "versions.json"), "Keep pinned trials separate")

    def test_pinned_trial_keeps_its_own_directory_mapping(self):
        template = load(ROOT / "tests/build/profiles" / C)
        self.assertEqual(template, {"include": A, "parameters": {"backend": "rust"}})
        trial = selection(C, load(CONFIG / A), template)
        self.assertEqual((trial.frontend, trial.backend_dir), ("frontend", "rust-backend"))
        self.assertEqual(prepare_matrix.PROFILES["A"], Path(A).stem)
        self.assertEqual(prepare_matrix.PROFILES["C"], trial.profile)
        _, locations = prepare_matrix.mapping(False)
        self.assertEqual(locations["backend"], ("main", "backend"))
        self.assertEqual(locations[trial.frontend], ("main", "frontend"))
        self.assertEqual(locations[trial.backend_dir], ("feature/rust-rc-backend", "rust"))

    def test_shared_dependencies_keep_development_separate_from_candidates(self):
        tasks = load(CONFIG / "build-baseline.toml")["tasks"]
        inputs = ["frontend", "builder-backend"]
        expected = {
            "check": [],
            "builder": ["check"],
            "builder-backend": ["builder"],
            "frontend": ["builder"],
            "backend": inputs,
            "all": ["backend"],
            "test-framework": ["check"],
            "test-contract": inputs,
            "test-integration": ["backend"],
            "test-frontend": ["frontend"],
            "test-backend": inputs,
            "test": ["test-framework", "test-contract", "test-integration", "test-frontend", "test-backend"],
        }
        for candidate in ("package", "update"):
            expected[f"check-{candidate}"] = ["check"]
            expected[candidate] = [f"check-{candidate}", "test"]
        for name, dependencies in expected.items():
            with self.subTest(task=name):
                self.assertEqual(tasks[name].get("dependencies", []), dependencies)


if __name__ == "__main__":
    unittest.main()
