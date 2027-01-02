"""Exercise installed dependency checks and the wheel cache without any registry or container."""

import json
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.build import dependencies, dependency_checks


class WheelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.task = SimpleNamespace(
            downloads=self.root / "downloads",
            offline=False,
            data={
                "locks": {
                    p: "a" * 64
                    for p in (
                        "requirements.lock",
                        "requirements-package-probe.txt",
                        "requirements-dev.txt",
                        "requirements-test.txt",
                    )
                }
            },
        )
        self.image = self.enterContext(patch.object(dependencies, "image", return_value="base"))
        self.jobs = []
        self.files = []

        def run(task, work, command, *, label, mounts, network=False, **kwargs):
            self.jobs.append((label, network, command))
            path, target, writable = mounts[0]
            self.assertEqual(target, "/cache/wheels")
            self.assertEqual(writable, network)
            if network:
                (path / "dependency.whl").write_bytes(b"wheel")
            else:
                self.files.append(path)
                self.assertIn("pip check", command)
                self.assertIn("PIP_NO_INDEX=1", command)

        self.runner = self.enterContext(patch.object(dependencies, "run", side_effect=run))

    def install(self, **modes):
        dependencies.python(self.task, self.root, **modes)
        return self.files[-1]

    def test_every_venv_runs_the_matching_inventory_after_pip_check(self):
        for mode, options in (
            ("runtime", {}),
            ("tests", {"tests": True}),
            ("candidate", {"candidate": True}),
        ):
            with self.subTest(mode=mode):
                self.install(**options)
                self.assertEqual(
                    self.jobs[-1][2].splitlines()[-2:],
                    [
                        "/work/venv/bin/python -m pip check",
                        f"/work/venv/bin/python -B -m scripts.build.dependency_checks {mode}",
                    ],
                )

    def test_reuse_downloads_but_install_and_check_in_each_task(self):
        first = self.install()
        self.assertEqual(self.install(), first)
        self.assertEqual(
            [j[:2] for j in self.jobs], [("install", True), ("python", False), ("python", False)]
        )
        self.task.offline = True
        self.assertEqual(self.install(), first)
        with self.assertRaisesRegex(ValueError, "Missing offline"):
            self.install(tests=True)
        self.task.offline = False
        dev = self.install(tests=True)
        self.assertIn("requirements-dev.txt", self.jobs[-1][-1])
        candidate = self.install(candidate=True)
        self.assertNotIn("requirements-dev.txt", self.jobs[-1][-1])
        self.assertIn("--target /work/test-client", self.jobs[-1][-1])
        self.assertEqual(len({first, dev, candidate}), 3)
        self.task.data["locks"]["requirements-test.txt"] = "b" * 64
        self.assertNotEqual(self.install(tests=True), dev)
        self.assertNotEqual(self.install(candidate=True), candidate)
        self.assertEqual(self.install(), first)
        self.image.return_value = "other"
        self.assertNotEqual(self.install(), first)
        self.image.return_value = "base"
        self.task.data["locks"]["requirements.lock"] = "c" * 64
        self.assertNotEqual(self.install(), first)

    def test_tampering_and_interrupted_install_do_not_publish_or_fall_back(self):
        original = self.runner.side_effect
        self.runner.side_effect = RuntimeError("interrupted")
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            self.install()
        self.assertEqual(list((self.task.downloads / "wheels").iterdir()), [])
        self.runner.side_effect = original
        wheel = self.install() / "dependency.whl"
        wheel.write_bytes(b"altered")
        for offline in (False, True):
            self.task.offline = offline
            with self.assertRaisesRegex(ValueError, "Invalid Python wheel cache"):
                self.install()
        wheel.write_bytes(b"wheel")
        extra = wheel.with_name("extra.whl")
        extra.symlink_to(wheel)
        with self.assertRaisesRegex(ValueError, "Unexpected member"):
            self.install()
        self.assertEqual(len(self.jobs), 2)

    def test_prepared_flat_wheels_only_used_for_offline_installs(self):
        folder = self.task.downloads / "wheels"
        self.task.downloads.mkdir(mode=0o700)
        folder.mkdir(mode=0o700)
        (folder / "manual.whl").write_bytes(b"wheel")
        self.task.offline = True
        self.assertEqual(self.install(), folder)
        self.assertEqual(self.jobs[0][:2], ("python", False))
        self.task.offline = False
        self.assertNotEqual(self.install(), folder)


class PythonInventoryTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = base / "src"
        (self.root / "scripts").mkdir(parents=True)
        policy = Path(__file__).resolve().parents[2] / "scripts/audit-dependencies.py"
        shutil.copyfile(policy, self.root / "scripts/audit-dependencies.py")
        (self.root / "requirements.lock").write_text(
            'demo_lib==1.0\nindirect==2.0\nunused==1.0; python_version < "2"\n'
        )
        (self.root / "requirements.txt").write_text("Demo-Lib==1.0\n")
        (self.root / "requirements-package-probe.txt").write_text("probe==3.0\n")
        (self.root / "requirements-test.txt").write_text("client==4.0\n")
        (self.root / "requirements-dev.txt").write_text("-r requirements-test.txt\npip-audit==5.0\n")
        self.versions = {"demo-lib": "1.0", "indirect": "2.0", "probe": "3.0"}
        self.enterContext(patch.object(dependency_checks.metadata, "version", self.versions.__getitem__))
        self.enterContext(patch.object(dependency_checks.sqlite3, "sqlite_version", "3.54.1"))

    def test_only_active_exact_direct_pins_in_the_runtime_lock(self):
        dependency_checks.python_inventory(self.root, "runtime")
        for direct in ("demo-lib==1.1", "other==1.0", "demo-lib>=1.0", "demo-lib==1.*"):
            with self.subTest(direct=direct), self.assertRaises(ValueError):
                (self.root / "requirements.txt").write_text(direct)
                dependency_checks.python_inventory(self.root, "runtime")

    def test_locked_versions_and_devtools_must_be_installed_exactly(self):
        self.versions.update({"client": "4.0", "pip-audit": "5.0"})
        dependency_checks.python_inventory(self.root, "tests")
        for name in self.versions.copy():
            with self.subTest(name=name), patch.dict(self.versions, {name: "0.0"}):
                with self.assertRaisesRegex(ValueError, f"Installed Python version mismatch for {name}"):
                    dependency_checks.python_inventory(self.root, "tests")

    def test_candidate_checks_the_separate_test_client_even_if_venv_matches(self):
        self.versions["client"] = "4.0"
        dist = self.root.parent / "test-client/client-4.0.dist-info"
        dist.mkdir(parents=True)
        info = dist / "METADATA"
        info.write_text("Name: client\nVersion: 4.0\n")
        dependency_checks.python_inventory(self.root, "candidate")
        info.write_text("Name: client\nVersion: 3.0\n")
        with self.assertRaisesRegex(ValueError, "test client differs"):
            dependency_checks.python_inventory(self.root, "candidate")


class WebInventoryTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.task = SimpleNamespace(downloads=self.work / "downloads", offline=True)
        self.install = self.enterContext(patch.object(dependencies, "run"))

    def fixture(self, folder):
        web = self.work / folder
        web.mkdir(parents=True)
        pkg = {
            "name": "app",
            "version": "1.0.0",
            "dependencies": {"vue": "2.0.0"},
            "devDependencies": {"@types/node": "3.0.0"},
        }
        (web / "package.json").write_text(json.dumps(pkg))
        packages = {"": pkg}
        for name, version in (pkg["dependencies"] | pkg["devDependencies"]).items():
            entry = "node_modules/" + name
            packages[entry] = {"version": version}
            (web / entry).mkdir(parents=True)
            (web / entry / "package.json").write_text(json.dumps({"name": name, "version": version}))
        (web / "package-lock.json").write_text(json.dumps({"lockfileVersion": 3, "packages": packages}))
        return web

    def test_reject_mismatched_root_and_direct_resolutions_before_install(self):
        for folder in ("src/frontend", "src/rust-frontend"):
            web = self.fixture(folder)
            lock = web / "package-lock.json"
            original = lock.read_bytes()
            for path, field in (
                ("", "devDependencies"),
                ("node_modules/vue", "version"),
                ("node_modules/@types/node", "version"),
            ):
                with self.subTest(folder=folder, path=path):
                    data = json.loads(original)
                    data["packages"][path][field] = "0.0.0"
                    lock.write_text(json.dumps(data))
                    with self.assertRaisesRegex(ValueError, "npm .* mismatch"):
                        dependencies.npm(self.task, self.work, "/work/" + folder)
        self.install.assert_not_called()

    def test_check_installed_versions_after_ci_in_the_selected_web_directory(self):
        for folder in ("src/frontend", "src/rust-frontend", "previous/frontend"):
            web = self.fixture(folder)
            dependencies.npm(self.task, self.work, "/work/" + folder)
            self.assertEqual(self.install.call_args.kwargs["env"]["WEB"], "/work/" + folder)
            for name in ("vue", "@types/node"):
                path = web / "node_modules" / name / "package.json"
                original = path.read_bytes()
                with self.subTest(folder=folder, name=name):
                    self.install.side_effect = lambda *a, **kw: path.write_text(
                        json.dumps({"name": name, "version": "9.0.0"})
                    )
                    with self.assertRaisesRegex(ValueError, "Installed npm version mismatch"):
                        dependencies.npm(self.task, self.work, "/work/" + folder)
                    self.install.side_effect = None
                    path.write_bytes(original)
