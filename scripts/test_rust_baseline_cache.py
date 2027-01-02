"""Exercise the baseline cache helper using only synthetic npm packages."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import rust_baseline_cache as cache


def package(name):
    body = io.BytesIO()
    with tarfile.open(fileobj=body, mode="w:gz") as archive:
        manifest = json.dumps({"name": name, "version": "1.0.0"}).encode()
        for filename, data in (("package.json", manifest), ("index.js", b"module.exports = 1;\n")):
            info = tarfile.TarInfo("package/" + filename)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return body.getvalue()


def snapshot(path):
    return {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()}


class BaselineCache(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=cache.scratch_root())))
        self.project = self.root / "web"
        self.old = self.root / "old"
        self.external = self.root / "external"
        self.output = self.root / "new"
        for folder in (self.project, self.old, self.external):
            folder.mkdir()
        root = {
            "name": "synthetic-web",
            "version": "1.0.0",
            "dependencies": {"alpha": "1.0.0", "@fixture/beta": "1.0.0"},
            "optionalDependencies": {"other-os": "1.0.0"},
        }
        (self.project / "package.json").write_text(json.dumps(root))
        self.packages = {"": root}
        self.archives = {}
        for name in ("alpha", "@fixture/beta", "other-os"):
            data = self.archives[name] = package(name)
            self.packages["node_modules/" + name] = {
                "version": "1.0.0",
                "resolved": f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-1.0.0.tgz",
                "integrity": cache.integrity(data),
            }
        self.packages["node_modules/other-os"].update(optional=True, os=["darwin"])
        self.lock = self.project / "package-lock.json"
        self.lock.write_text(json.dumps({**root, "lockfileVersion": 3, "packages": self.packages}))
        self.expected = hashlib.sha256(self.lock.read_bytes()).hexdigest()
        self.first = self.put(self.old, "alpha")
        self.second = self.external / "untrusted-filename.tgz"
        self.second.write_bytes(self.archives["@fixture/beta"])
        self.options = ["--tarballs", str(self.external), "--output-cache", str(self.output)]

    def put(self, base, package_name):
        data = self.archives[package_name]
        h = hashlib.sha512(data).hexdigest()
        path = base / "_cacache/content-v2/sha512" / h[:2] / h[2:4] / h[4:]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def invoke(self, status, *options, scope="linux-x64", expected=None):
        args = ["--lockfile", str(self.lock), "--cache", str(self.old), "--scope", scope, *options]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = cache.main(args, expected=expected or self.expected)
        self.assertEqual(result, status, err.getvalue())
        if out.getvalue():
            self.assertFalse(err.getvalue())
            return json.loads(out.getvalue())
        self.assertEqual(status, 2)
        self.assertTrue(err.getvalue())
        return None

    def test_full_report_and_partial_input_do_not_publish(self):
        report = self.invoke(1)
        self.assertEqual(report["all"], {"total": 3, "verified": 1, "missing": 2})
        self.assertEqual(report["linuxX64"], {"total": 2, "verified": 1, "missing": 1})
        beta, other = report["missing"]
        self.assertEqual(beta["name"], "@fixture/beta")
        self.assertEqual(beta["integrity"], cache.integrity(self.second.read_bytes()))
        self.assertEqual(beta["resolved"], self.packages["node_modules/@fixture/beta"]["resolved"])
        self.assertFalse(other["linuxX64"])
        with patch.object(cache, "cache_add") as add:
            report = self.invoke(1, *self.options, scope="all")
            add.assert_not_called()
        self.assertFalse(report["scopeReady"])
        self.assertFalse(self.output.exists())

    def test_real_npm_cache_add_then_offline_ci(self):
        initial = snapshot(self.root)
        with patch.dict(os.environ, npm_config_offline="false", npm_config_cache=str(self.old)):
            report = self.invoke(0, *self.options)
        self.assertTrue(report["cacheCreated"])
        self.assertEqual(report["suppliedTarballs"], 1)
        self.assertEqual(report["all"]["missing"], 1)
        self.assertEqual(report["linuxX64"]["missing"], 0)
        self.assertEqual({p.name for p in self.output.iterdir()}, {"_cacache"})
        self.assertEqual({p.name for p in (self.output / "_cacache").iterdir()}, {"content-v2"})
        remaining = {p: v for p, v in snapshot(self.root).items() if p.parts[0] != self.output.name}
        self.assertEqual(remaining, initial)
        # Remove every input except the two original package manifests. Only
        # the new content-addressable cache is available during installation.
        shutil.rmtree(self.old)
        shutil.rmtree(self.external)
        subprocess.run(
            ["npm", "ci", "--offline", "--ignore-scripts", "--no-audit", "--no-fund", "--cache", self.output],
            cwd=self.project,
            env={
                "PATH": "/usr/local/bin:/usr/bin:/bin",
                "HOME": str(self.root),
                "TMPDIR": str(self.root),
                "TEMP": str(self.root),
                "TMP": str(self.root),
                "npm_config_offline": "true",
                "npm_config_update_notifier": "false",
                "npm_config_userconfig": str(self.root / "empty-user"),
                "npm_config_globalconfig": str(self.root / "empty-global"),
            },
            capture_output=True,
            check=True,
            timeout=45,
        )
        deps = self.project / "node_modules"
        for name in ("alpha", "@fixture/beta"):
            self.assertEqual((deps / name / "index.js").read_bytes(), b"module.exports = 1;\n")
        self.assertFalse((deps / "other-os").exists())
        self.assertEqual(hashlib.sha256(self.lock.read_bytes()).hexdigest(), self.expected)

    def test_all_platforms_and_multiple_read_only_caches(self):
        more = self.root / "more"
        self.put(more, "other-os")
        self.put(more, "@fixture/beta")
        initial = snapshot(self.root)
        report = self.invoke(0, "--cache", str(more), scope="all")
        self.assertEqual(report["missing"], [])
        self.assertFalse(report["cacheCreated"])
        self.assertEqual(snapshot(self.root), initial)

    def test_corrupt_cache_is_reported_even_when_other_cache_is_valid(self):
        more = self.root / "more"
        self.put(more, "alpha")
        self.first.write_bytes(b"corrupt")
        result = self.invoke(2, "--cache", str(more), *self.options)
        self.assertEqual(len(result["corrupt"]), 1)
        bad = result["corrupt"][0]
        self.assertEqual((bad["name"], bad["cacheIndex"]), ("alpha", 0))
        self.assertEqual(bad["actualIntegrity"], cache.integrity(b"corrupt"))
        self.assertFalse(result["scopeReady"])
        self.assertFalse(self.output.exists())

    def test_original_lock_pin_and_malformed_records(self):
        self.assertIsNone(self.invoke(2, *self.options, expected=cache.RC1_LOCK))
        original = self.lock.read_bytes()
        self.lock.write_bytes(original + b"\n")
        self.assertIsNone(self.invoke(2, *self.options))
        for changes in (
            {"resolved": "https://registry.example.invalid/alpha/-/alpha-1.0.0.tgz"},
            {"resolved": "file:outside.tgz"},
            {"integrity": "sha1-YWJj"},
            {"integrity": "sha512-YWJj"},
            {"integrity": "sha512-@@@@@"},
            {"link": True},
        ):
            with self.subTest(changes=changes):
                lock = json.loads(original)
                lock["packages"]["node_modules/alpha"].update(changes)
                self.lock.write_text(json.dumps(lock))
                digest = hashlib.sha256(self.lock.read_bytes()).hexdigest()
                self.assertIsNone(self.invoke(2, *self.options, expected=digest))
        self.assertFalse(self.output.exists())

    def test_tarballs_are_checked_before_npm(self):
        with patch.object(cache, "cache_add") as add:
            for filename, data in (
                ("unknown.tgz", b"not locked"),
                ("another.tgz", self.second.read_bytes()),
                ("extra.txt", b"ignore me"),
            ):
                path = self.external / filename
                path.write_bytes(data)
                self.assertIsNone(self.invoke(2, *self.options))
                path.unlink()
            (self.external / "linked.tgz").symlink_to(self.first)
            self.assertIsNone(self.invoke(2, *self.options))
            add.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_reject_cache_link_and_existing_or_nested_output(self):
        self.output.mkdir()
        self.assertIsNone(self.invoke(2, *self.options))
        self.assertEqual(list(self.output.iterdir()), [])
        self.output.rmdir()
        for path in (self.old / "nested", self.external / "nested"):
            self.assertIsNone(self.invoke(2, *self.options[:-1], str(path)))
            self.assertFalse(path.exists())
        self.first.unlink()
        self.first.symlink_to(self.second)
        self.assertIsNone(self.invoke(2, *self.options))
        self.assertFalse(self.output.exists())

    def test_npm_error_and_missing_blobs_do_not_publish(self):
        before = set(cache.scratch_root().iterdir())
        for failure in (subprocess.CalledProcessError(1, "npm"), None):
            with patch.object(cache, "cache_add", side_effect=failure):
                self.assertIsNone(self.invoke(2, *self.options))
            self.assertFalse(self.output.exists())
            self.assertEqual(set(cache.scratch_root().iterdir()), before)

    def test_changed_tarball_is_rejected_before_npm(self):
        original = cache.supplied

        def change(packages, folder):
            sources = original(packages, folder)
            self.second.write_bytes(b"changed after scan")
            return sources

        with patch.object(cache, "supplied", change), patch.object(cache, "cache_add") as add:
            self.assertIsNone(self.invoke(2, *self.options))
            add.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_changed_lock_after_npm_is_rejected(self):
        original = cache.cache_add

        def change(*args):
            original(*args)
            self.lock.write_bytes(self.lock.read_bytes() + b"\n")

        with patch.object(cache, "cache_add", change):
            self.assertIsNone(self.invoke(2, *self.options))
        self.assertFalse(self.output.exists())

    def test_concurrent_output_wins_without_replacement(self):
        original = cache.cache_add

        def publish(*args):
            original(*args)
            self.output.mkdir()
            (self.output / "other").write_bytes(b"untouched")

        with patch.object(cache, "cache_add", publish):
            self.assertIsNone(self.invoke(2, *self.options))
        self.assertEqual(snapshot(self.output), {Path("other"): b"untouched"})


if __name__ == "__main__":
    os.umask(0o077)
    unittest.main()
