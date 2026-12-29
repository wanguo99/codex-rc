"""F24-099. Exercise real portable staging and both compression formats on private fixtures."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rust_retain_assets as retain

PREVIOUS = "a" * 40
COMMIT = "b" * 40
EARLIER = "c" * 40
SHARED = "assets/common.test-abCd_E00.js"
CURRENT = "assets/App-cc123456.js"
ENTRY = "assets/App-aa123456.js"
LAZY = "assets/SessionWorkspace-abcd1234.js"
STYLE = "assets/SessionWorkspace-efgh5678.css"
FONT = "assets/Face-12345678.woff2"
INDEX = "index.html"
MANIFEST = "portable-release.json"


def encoded(data):
    return (json.dumps(data, sort_keys=True) + "\n").encode()


def digest(body):
    return hashlib.sha256(body).hexdigest()


def tree_digest(files):
    tree = hashlib.sha256()
    for name, body in sorted(files.items()):
        tree.update(name.encode() + b"\0" + hashlib.sha256(body).digest())
    return tree.hexdigest()


def compressed(name, body):
    script = (
        "process.stdout.write(require('node:zlib').brotliCompressSync(require('node:fs').readFileSync(0)))"
    )
    br = subprocess.run(["node", "-e", script], input=body, check=True, capture_output=True, timeout=10)
    return {name: body, name + ".gz": gzip.compress(body, mtime=0), name + ".br": br.stdout}


def shell(entry):
    return f'<!doctype html><head><script type="module" src="/{entry}"></script></head>'.encode()


def record(files, name):
    body = files[name]
    return {"name": Path(name).name, "bytes": len(body), "sha256": digest(body)}


def snapshot(root):
    result = {}
    for name, data in retain.workbench(root).items():
        stat = (root / name).stat()
        result[name] = (stat.st_ino, stat.st_mtime_ns, data)
    return result


def bind_previous(work):
    files = retain.workbench(work / "previous/frontend/dist")
    report = {
        "commit": PREVIOUS,
        "rustCommit": PREVIOUS,
        "webCommit": PREVIOUS,
        "webVersion": "1.0.0",
        "buildProfile": "package",
        "os": "linux",
        "arch": "x86_64",
        "apiVersion": 2,
        "coreSessionsOnly": True,
        "frontendFiles": len(files),
        "frontendSha256": tree_digest(files),
    }
    (work / "previous/package-info.json").write_bytes(encoded(report))
    (work / "observed.json").write_bytes(encoded(report))
    return report


def bind_current(work):
    files = retain.workbench(work / "src/frontend/dist")
    report = {
        "encoded": sum(name.endswith((".gz", ".br")) for name in files),
        "files": {name: digest(body) for name, body in files.items()},
    }
    (work / "t/asset-budgets.json").write_bytes(encoded(report))


def fixture(work, old, current):
    (work / "t").mkdir(exist_ok=True)
    for prefix, files in (("previous", old), ("src", current)):
        frontend = work / prefix / "frontend"
        retain.write_files(frontend / "dist", files)
        (frontend / "package.json").write_bytes(encoded({"version": "1.0.0", "type": "module"}))
    bind_previous(work)
    bind_current(work)


class RetentionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        retain.offline()
        cls.current = {
            INDEX: shell(CURRENT),
            "sw.js": b"/* current worker */",
            "assets/boot.js": b"/* current bootstrap */",
            SHARED: b"export const common = true",
            **compressed(CURRENT, b"export default 1;\n" + b" " * 1400),
        }
        cls.previous = {
            INDEX: shell(ENTRY),
            "sw.js": b"/* old worker */",
            "assets/boot.js": b"/* old bootstrap */",
            "assets/old.js": b"not immutable",
            "assets/private-abcd1234.sqlite3": b"synthetic excluded file",
            "assets/nested/old-12345678.js": b"not top-level",
            "icons/icon-192.png": b"old icon",
            SHARED: cls.current[SHARED],
            FONT: b"synthetic typeface",
            ENTRY: b'export const lazy = base => import(new URL("SessionWorkspace-abcd1234.js", base));',
            **compressed(LAZY, b"export const result = 42;\n" + b" " * 1200),
            **compressed(STYLE, b".previous { color: green }\n" * 64),
        }

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=retain.offline())
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.old = self.work / "previous/frontend/dist"
        self.dist = self.work / "src/frontend/dist"

    def prepare(self, previous=None, current=None):
        fixture(self.work, previous or self.previous, current or self.current)

    def stage(self, verify=False):
        return retain.retain(self.work, PREVIOUS, COMMIT, verify=verify)

    def test_old_lazy_module_is_loadable_from_new_dist_and_retries_are_read_only(self):
        self.prepare()
        old = snapshot(self.old)
        clean = snapshot(self.dist)
        with self.assertRaisesRegex(ValueError, "stale staged release"):
            self.stage(verify=True)
        self.assertEqual(snapshot(self.dist), clean)
        result = self.stage()
        self.assertTrue(result["changed"])
        self.assertEqual((result["retained"], result["shared"], result["skippedEncodings"]), (4, 1, 0))
        staged = retain.workbench(self.dist)
        names = [ENTRY, LAZY, STYLE, FONT]
        additions = {name for name in self.previous if name.removesuffix(".br").removesuffix(".gz") in names}
        self.assertEqual(staged.keys() - self.current.keys(), additions | {MANIFEST})
        for name in additions:
            self.assertEqual(staged[name], self.previous[name])
        after = snapshot(self.dist)
        for name, original in clean.items():
            if name != INDEX:
                self.assertEqual(after[name], original)
        self.assertEqual(result["frontendSha256"], tree_digest(staged))
        manifest = json.loads(staged[MANIFEST])
        self.assertEqual(manifest["commit"], COMMIT)
        self.assertEqual(manifest["previousCommit"], PREVIOUS)
        self.assertEqual(manifest["previousIndexSha256"], digest(self.previous[INDEX]))
        self.assertEqual(manifest["currentIndexSha256"], digest(staged[INDEX]))
        self.assertEqual(manifest["assetHistory"], [sorted(Path(n).name for n in [*names, SHARED])])
        self.assertEqual(manifest["shared"], [record(self.previous, SHARED)])
        self.assertCountEqual(manifest["retained"], [record(self.previous, name) for name in names])
        self.assertEqual(retain.clean_index(staged[INDEX], COMMIT), self.current[INDEX])
        # Only the synthetic predecessor entry is loaded first. Resolve its delayed
        # import against the already-updated public root, with no server or network.
        script = """
import { pathToFileURL } from 'node:url'
import assert from 'node:assert/strict'
const old = await import(pathToFileURL(process.argv[1]))
const loaded = await old.lazy(pathToFileURL(process.argv[2] + '/'))
assert.equal(loaded.result, 42)
"""
        subprocess.run(
            ["node", "--input-type=module", "-e", script, self.old / ENTRY, self.dist / "assets"],
            check=True,
            timeout=10,
        )
        for verify in (False, True):
            self.assertFalse(self.stage(verify=verify)["changed"])
            self.assertEqual(snapshot(self.dist), after)
        self.assertEqual(old, snapshot(self.old))
        self.assertFalse((self.dist.parent / ".static-asset-retention.json").exists())

    def test_same_build_has_only_shared_assets_no_stamp_and_no_writes(self):
        self.prepare(previous=self.current)
        old, clean = snapshot(self.old), snapshot(self.dist)
        for verify in (False, True):
            result = self.stage(verify=verify)
            self.assertFalse(result["changed"])
            self.assertEqual((result["retained"], result["shared"]), (0, 2))
            self.assertEqual(result["frontendSha256"], tree_digest(self.current))
        self.assertEqual(snapshot(self.old), old)
        self.assertEqual(snapshot(self.dist), clean)
        self.assertFalse((self.dist / MANIFEST).exists())

    def test_corrupt_optional_encodings_are_omitted_with_identity_intact(self):
        self.prepare(
            previous=self.previous
            | {
                LAZY + ".gz": gzip.compress(b"wrong content", mtime=0),
                LAZY + ".br": b"bad brotli",
                STYLE + ".br": self.previous[STYLE + ".br"] + b"trailing bytes",
            }
        )
        before = snapshot(self.old)
        report = self.stage()
        self.assertEqual(report["skippedEncodings"], 3)
        staged = retain.workbench(self.dist)
        self.assertEqual(staged[LAZY], self.previous[LAZY])
        self.assertEqual(staged[STYLE], self.previous[STYLE])
        self.assertEqual(staged[STYLE + ".gz"], self.previous[STYLE + ".gz"])
        self.assertFalse({LAZY + ".gz", LAZY + ".br", STYLE + ".br"} & staged.keys())
        self.assertEqual(snapshot(self.old), before)

    def test_source_commit_and_full_rebuilt_digest_must_match_observed_report(self):
        self.prepare()
        clean = snapshot(self.dist)
        baseline = bind_previous(self.work)
        previous = self.work / "previous/package-info.json"
        observed = self.work / "observed.json"
        for field, bad in (
            ("commit", COMMIT),
            ("rustCommit", EARLIER),
            ("webCommit", COMMIT),
            ("webVersion", "2.0.0"),
            ("frontendFiles", len(self.previous) - 1),
            ("frontendSha256", "0" * 64),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                previous.write_bytes(encoded(baseline | {field: bad}))
                observed.write_bytes(previous.read_bytes())
                self.stage()
        previous.write_bytes(encoded(baseline))
        with self.assertRaisesRegex(ValueError, "report changed"):
            self.stage()
        missing = encoded({key: value for key, value in baseline.items() if key != "frontendSha256"})
        previous.write_bytes(missing)
        observed.write_bytes(missing)
        with self.assertRaisesRegex(ValueError, "no verifiable Web digest"):
            self.stage()
        previous.write_bytes(encoded(baseline))
        observed.write_bytes(previous.read_bytes())
        for name in (INDEX, "sw.js", LAZY, LAZY + ".br", "assets/boot.js"):
            path = self.old / name
            path.write_bytes(self.previous[name] + b"!")
            with self.subTest(source=name), self.assertRaisesRegex(ValueError, "previous package"):
                self.stage()
            path.write_bytes(self.previous[name])
        for commit in (PREVIOUS, "B" * 40, "abcd"):
            with self.assertRaisesRegex(ValueError, "distinct"):
                retain.retain(self.work, PREVIOUS, commit)
        self.assertEqual(snapshot(self.dist), clean)

    def test_fingerprint_collisions_and_bad_candidate_variants_leave_inputs_alone(self):
        self.prepare(previous=self.previous | {SHARED: b"collision"})
        clean = snapshot(self.dist)
        with self.assertRaisesRegex(ValueError, "Immutable asset"):
            self.stage()
        self.assertEqual(snapshot(self.dist), clean)
        (self.old / SHARED).write_bytes(self.previous[SHARED])
        bind_previous(self.work)
        for name in (LAZY + ".gz", CURRENT + ".gz", CURRENT + ".br", "assets/boot.js.br"):
            path = self.dist / name
            path.write_bytes(b"wrong")
            bind_current(self.work)
            before = snapshot(self.dist)
            with self.subTest(encoding=name), self.assertRaisesRegex(ValueError, "compression"):
                self.stage()
            self.assertEqual(snapshot(self.dist), before)
            if name in self.current:
                path.write_bytes(self.current[name])
            else:
                path.unlink()

    def test_rejects_links_stale_or_forged_clean_receipt(self):
        self.prepare()
        for root, name in (
            (self.old, "assets"),
            (self.old, LAZY),
            (self.old, LAZY + ".gz"),
            (self.dist, INDEX),
            (self.dist, SHARED),
            (self.work / "t", "asset-budgets.json"),
        ):
            original = root / name
            saved = self.work / "saved"
            original.rename(saved)
            original.symlink_to(saved)
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.stage()
            original.unlink()
            saved.rename(original)
        scratch = self.dist.parent / ".static-asset-retention.json"
        scratch.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.stage()
        scratch.unlink()
        (self.dist / LAZY).write_bytes(self.previous[LAZY])
        with self.assertRaisesRegex(ValueError, "receipt"):
            self.stage()
        self.assertFalse((self.dist / MANIFEST).exists())

    def test_prior_shared_stamp_is_bound_and_third_source_is_never_inherited(self):
        files = dict(self.previous)
        names = [ENTRY, SHARED, LAZY, STYLE, FONT]
        marker = f'<meta name="codex-rc-build" content="{PREVIOUS}">\n</head>'.encode()
        files[INDEX] = files[INDEX].replace(b"</head>", marker)
        metadata = {
            "format": 1,
            "commit": PREVIOUS,
            "previousCommit": EARLIER,
            "currentIndexSha256": digest(files[INDEX]),
            "previousIndexSha256": digest(b"earlier"),
            "retained": [],
            "shared": [record(files, name) for name in names],
            "assetHistory": [],
        }
        self.prepare(previous=files | {MANIFEST: encoded(metadata)})
        third = {
            "shared": metadata["shared"][1:],
            "retained": [record(files, ENTRY)],
            "assetHistory": [sorted(Path(name).name for name in names)],
        }
        for changes, error in (
            (third, "inherited assets"),
            ({"commit": EARLIER}, "Stale retention"),
            ({"assetHistory": [["unknown-12345678.css"]]}, "history"),
            ({"shared": metadata["shared"] * 2}, "previous asset"),
        ):
            (self.old / MANIFEST).write_bytes(encoded(metadata | changes))
            bind_previous(self.work)
            with self.assertRaisesRegex(ValueError, error):
                self.stage()
            self.assertEqual(retain.workbench(self.dist), self.current)
        (self.old / MANIFEST).write_bytes(encoded(metadata))
        bind_previous(self.work)
        self.stage()
        result = json.loads((self.dist / MANIFEST).read_bytes())
        self.assertEqual(result["previousCommit"], PREVIOUS)
        self.assertEqual(result["previousIndexSha256"], digest(files[INDEX]))
        self.assertNotIn(EARLIER.encode(), (self.dist / MANIFEST).read_bytes())

    def test_retries_refuse_drift_in_index_history_and_retained_encodings(self):
        self.prepare()
        self.stage()
        valid = retain.workbench(self.dist)
        metadata = json.loads(valid[MANIFEST])
        for name, bad in (
            (INDEX, valid[INDEX].replace(COMMIT.encode(), EARLIER.encode())),
            (MANIFEST, encoded(metadata | {"previousCommit": EARLIER})),
            (MANIFEST, encoded(metadata | {"previousIndexSha256": "0" * 64})),
            (MANIFEST, encoded(metadata | {"retained": metadata["retained"][:-1]})),
            (LAZY, b"tampered"),
            (LAZY + ".gz", b"tampered"),
            (LAZY + ".br", b"tampered"),
        ):
            (self.dist / name).write_bytes(bad)
            before = snapshot(self.dist)
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.stage()
            self.assertEqual(snapshot(self.dist), before)
            (self.dist / name).write_bytes(valid[name])
        (self.dist / MANIFEST).unlink()
        with self.assertRaisesRegex(ValueError, "without manifest"):
            self.stage()

    def test_concurrent_receipt_change_is_rejected_before_publication(self):
        self.prepare()
        before = snapshot(self.dist)
        prepare = retain.prepare
        for name in ("previous/package-info.json", "observed.json", "t/asset-budgets.json"):
            path = self.work / name
            original = path.read_bytes()

            def changed(*args):
                staged = prepare(*args)
                path.write_bytes(original + b" ")
                return staged

            with patch.object(retain, "prepare", side_effect=changed):
                with self.subTest(receipt=name), self.assertRaisesRegex(ValueError, "Input changed"):
                    self.stage()
            self.assertEqual(snapshot(self.dist), before)
            self.assertEqual(path.read_bytes(), original + b" ")
            path.write_bytes(original)

    def test_late_write_failure_removes_only_our_additions(self):
        self.prepare()
        before = snapshot(self.dist)
        with patch.object(os, "replace", side_effect=OSError("fixture")):
            with self.assertRaisesRegex(OSError, "fixture"):
                self.stage()
        self.assertEqual(snapshot(self.dist), before)
        link = os.link

        def compete(source, destination):
            if destination.name == MANIFEST:
                destination.write_bytes(b"other writer")
            return link(source, destination)

        with patch.object(os, "link", side_effect=compete):
            with self.assertRaises(FileExistsError):
                self.stage()
        self.assertEqual((self.dist / MANIFEST).read_bytes(), b"other writer")
        self.assertEqual(snapshot(self.dist).keys() - before.keys(), {MANIFEST})
        self.assertFalse(list(self.dist.glob(".retain-*")))
        self.assertEqual(retain.workbench(self.old), self.previous)

    def test_real_budget_audit_accepts_the_staged_distribution(self):
        web = retain.ROOT / "frontend"
        stock = retain.workbench(web / "dist")
        extra = {name: body for name, body in self.previous.items() if name.startswith((LAZY, STYLE))}
        self.assertTrue(extra.keys().isdisjoint(stock))
        self.prepare(previous=stock | extra, current=stock)
        scripts = self.dist.parent / "scripts"
        scripts.mkdir()
        shutil.copyfile(web / "scripts/check-build-budget.mjs", scripts / "check-build-budget.mjs")

        def audit():
            return subprocess.check_output(["node", retain.AUDIT, self.dist.parent], timeout=30)

        raw = audit()
        (self.work / "t/asset-budgets.json").write_bytes(raw)
        clean = json.loads(raw)
        result = self.stage()
        self.assertEqual(result["retained"], 2)
        staged = json.loads(audit())
        self.assertEqual(staged["budget"], clean["budget"])
        self.assertEqual(staged["encoded"], clean["encoded"] + 4)
        self.assertEqual(staged["files"].keys() - clean["files"].keys(), extra.keys() | {MANIFEST})
        self.assertEqual((self.work / "t/asset-budgets.json").read_bytes(), raw)
        self.assertFalse(self.stage(verify=True)["changed"])


if __name__ == "__main__":
    unittest.main()
