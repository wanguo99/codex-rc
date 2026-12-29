"""F24-161. Compare synthetic multi-release exports with the stock offline Node writer."""

import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rust_retained_history import plan_history, verify_previous_index, verify_staged

WRITER = Path(__file__).resolve().parents[1] / "frontend/scripts/prepare-portable-release.mjs"
INDEX = "index.html"
REPORT = "portable-release.json"
FONT = "Face-abcd1234.woff2"
COMMON = "common.test-aB_34-78.js"
CSS = "Lazy-00000000.css"
RETURN = "Return-99999999.svg"


def entry(label):
    return f"App-{label * 8}.js"


def tree(label, *extras):
    main = entry(label)
    return {
        INDEX: f'<!doctype html><head><script src="/assets/{main}"></script></head>'.encode(),
        "sw.js": f"/* worker {label} */".encode(),
        "assets/boot.js": f"/* bootstrap {label} */".encode(),
        "assets/" + FONT: b"f",
        "assets/" + COMMON: b"export default 0",
        **{"assets/" + n: n.encode() for n in (main, *extras)},
    }


def manifest(report):
    return (json.dumps(report, indent=2) + "\n").encode()


def node(root, *args, data=b""):
    env = dict.fromkeys(("HOME", "TEMP", "TMP", "TMPDIR", "XDG_CACHE_HOME"), str(root))
    env["PATH"] = os.environ["PATH"]
    return subprocess.run(
        ["node", *args],
        input=data,
        stdout=subprocess.PIPE,
        cwd=root,
        env=env,
        umask=0o077,
        timeout=15,
        check=True,
    ).stdout


def scratch():
    root = Path(os.environ["TMPDIR"]).resolve(strict=True)
    if root.is_relative_to("/tmp") or os.geteuid() == 0 or os.listdir("/sys/class/net") != ["lo"]:
        raise RuntimeError("Use a private TMPDIR in the offline non-root builder")
    return tempfile.TemporaryDirectory(dir=root, prefix="history-")


def encoded(name, data):
    script = (
        "process.stdout.write(require('node:zlib').brotliCompressSync(require('node:fs').readFileSync(0)))"
    )
    with scratch() as tmp:
        br = node(Path(tmp), "-e", script, data=data)
    path = "assets/" + name
    return {path: data, path + ".gz": gzip.compress(data, mtime=0), path + ".br": br}


def stock(old, clean, before, after):
    with scratch() as tmp:
        root = Path(tmp)
        previous, current = root / "old/dist", root / "new/dist"
        for base, files in ((previous, old), (current, clean)):
            for name, body in files.items():
                path = base / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(body)
        node(root, WRITER, previous, current, before, after)
        return {p.relative_to(current).as_posix(): p.read_bytes() for p in current.rglob("*") if p.is_file()}


A, B, C, D = (label * 40 for label in "abcd")


class HistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first = tree("a") | encoded(CSS, b".lazy { color: green }\n" * 64)
        cls.second = stock(cls.first, tree("b", RETURN), A, B)
        cls.third = stock(cls.second, tree("c", RETURN), B, C)
        cls.clean = tree("d") | encoded(entry("d"), b"export default 4;\n" + b" " * 1200)
        cls.staged = stock(cls.third, cls.clean, C, D)

    def test_stock_generations_and_eviction(self):
        old = self.first | {
            "assets/nested/test-12345678.js": b"nested",
            "assets/old-12345678.sqlite3": b"excluded",
            "assets/old.js": b"mutable",
            "icons/icon-192.png": b"old icon",
        }
        groups = {n: tuple(sorted((FONT, COMMON, entry(n)))) for n in "bcd"}
        groups["a"] = tuple(sorted((FONT, COMMON, entry("a"), CSS)))
        before = A
        for i, (label, past) in enumerate(
            zip("bbcccde", ("a", "a", "ba", "ba", "ba", "cba", "dcb"), strict=True)
        ):
            after = f"{i + 1:040x}"
            clean = tree(label)
            staged = stock(old, clean, before, after)
            inputs = old.copy(), clean.copy(), staged.copy()
            plan = plan_history(old, clean, before, after)
            self.assertEqual(verify_staged(old, clean, staged, before, after), plan)
            self.assertEqual((old, clean, staged), inputs)
            self.assertEqual(plan.history, tuple(groups[n] for n in past))
            self.assertEqual(plan.evicted, {entry("a"), CSS} if label == "e" else set())
            self.assertEqual(plan.current, {entry(label), COMMON, FONT})
            self.assertEqual(plan.immutable, plan.current.union(*(groups[n] for n in past)))
            self.assertEqual(plan.origins["assets/" + COMMON], "shared")
            self.assertEqual(plan.origins["assets/" + entry(past[0])], "retained")
            self.assertFalse(plan.reusable)
            self.assertEqual(staged["sw.js"], clean["sw.js"])
            for suffix in ("", ".gz", ".br"):
                path = "assets/" + CSS + suffix
                self.assertEqual(staged.get(path), self.first[path] if label != "e" else None)
            if label == "e":
                with self.assertRaises(ValueError):
                    verify_staged(old, clean, staged | {"assets/" + CSS: old["assets/" + CSS]}, before, after)
            before, old = after, staged

    def test_restored_generation_is_removed_before_cutoff(self):
        old = tree("a", RETURN)
        b, c, d = tree("b"), tree("c", RETURN), tree("d")
        second = stock(old, b, A, B)
        third = stock(second, c, B, C)
        plan = verify_staged(second, c, third, B, C)
        self.assertNotIn(RETURN, plan.shared)
        self.assertNotIn(RETURN, plan.retained)
        fourth = stock(third, d, C, D)
        self.assertIn(RETURN, verify_staged(third, d, fourth, C, D).retained)
        restored = stock(fourth, b, D, A)
        plan = verify_staged(fourth, b, restored, D, A)
        self.assertEqual([set(g) - {COMMON, FONT, RETURN} for g in plan.history], [{entry(n)} for n in "dca"])
        self.assertFalse(plan.evicted)
        self.assertEqual(plan.retained.count(RETURN), 1)

    def test_disjoint_builds_keep_a_chunk_until_its_last_generation_expires(self):
        previous = {INDEX: b"<head></head>", "assets/" + entry("a"): b"a", "assets/" + RETURN: b"svg"}
        before = A
        for label in "bcdef":
            after = label * 40
            clean = {INDEX: b"<head></head>", "assets/" + entry(label): label.encode()}
            if label == "b":
                clean["assets/" + RETURN] = b"svg"
            staged = stock(previous, clean, before, after)
            plan = verify_staged(previous, clean, staged, before, after)
            self.assertEqual(plan.shared, (RETURN,) if label == "b" else ())
            self.assertEqual(RETURN in plan.immutable, label != "f")
            self.assertEqual(RETURN in plan.evicted, label == "f")
            previous, before = staged, after

    def test_backend_only_shortcut_requires_byte_identical_trees(self):
        clean = tree("b")
        plan = verify_staged(clean, clean, clean.copy(), A, B)
        self.assertTrue(plan.reusable)
        self.assertEqual(plan.history, ())
        self.assertEqual(set(plan.shared), plan.current)
        stamped = stock(clean, clean, A, B)
        self.assertEqual(verify_staged(clean, clean, stamped, A, B), plan)
        for previous in (stamped, self.second, clean | {"sw.js": b"other worker"}):
            with self.subTest(previous=previous[INDEX]), self.assertRaises(ValueError):
                verify_staged(previous, clean, clean, B, C)
            staged = stock(previous, clean, B, C)
            self.assertFalse(verify_staged(previous, clean, staged, B, C).reusable)

    def test_subset_generation_without_retained_files(self):
        old, clean = tree("a"), tree("a", RETURN)
        staged = stock(old, clean, A, B)
        plan = verify_staged(old, clean, staged, A, B)
        self.assertEqual(plan.retained, ())
        self.assertEqual(plan.history, (tuple(sorted(plan.previous_active)),))
        self.assertEqual(plan_history(staged, clean, B, C).history, plan.history)

    def test_stock_record_collation_differs_from_history_sort(self):
        prefixes = ["a", "A", "aa", "Aa", "AA", "aA", "D", "a.a", "a-a", "a_a", "_", "-", "0", "1"]
        shared = [prefix + "-c0d3_AbC.js" for prefix in prefixes]
        old = tree("a", *shared, *(n.replace(".js", ".css") for n in shared))
        clean = tree("b", *shared)
        staged = stock(old, clean, A, B)
        plan = verify_staged(old, clean, staged, A, B)
        self.assertNotEqual(list(plan.shared), sorted(plan.shared))
        self.assertEqual(plan.history[0], tuple(sorted(plan.previous_active)))
        plan_history(staged, old, B, C)

    def test_invalid_inputs_and_collisions_including_inherited_assets(self):
        for before, after in ((C, C), (None, D), (C, "D" * 40), (C, "abc"), (A, D)):
            with self.subTest(before=before, after=after), self.assertRaises(ValueError):
                plan_history(self.third, self.clean, before, after)
        for changes in (
            {INDEX: b"<head></head></head>"},
            {INDEX: b"<head></head>\xff"},
            {INDEX: self.third[INDEX]},
            {REPORT: self.third[REPORT]},
            {"assets/../index.html": b"unexpected"},
            {"assets/x-aaaaaaaa.js.gz": b"orphan"},
            {"assets/" + FONT + ".br": b"font"},
            {"assets/" + COMMON: b"changed shared"},
            {"assets/" + CSS: b"changed historical"},
            {"assets/" + entry("c"): b"changed previous"},
            {"sw.js": bytearray(b"mutable")},
        ):
            with self.subTest(path=list(changes)), self.assertRaises(ValueError):
                plan_history(self.third, self.clean | changes, C, D)
        with self.assertRaises(ValueError):
            plan_history({INDEX: b"no assets"}, self.clean, C, D)

    def test_previous_identity_and_exact_marker(self):
        report = json.loads(self.third[REPORT])
        index = self.third[INDEX]
        unmarked = tree("c", RETURN)[INDEX]
        marker = f'<meta name="codex-rc-build" content="{C}">\n'.encode()
        self.assertIn(marker, index)
        for bad in (
            unmarked,
            index.replace(marker, marker * 2),
            index.replace(C.encode(), B.encode()),
            index.replace(marker, marker + b" "),
            index + b"<!-- CODEX-RC-BUILD -->",
        ):
            forged = report | {"currentIndexSha256": sha256(bad).hexdigest()}
            with self.subTest(index=bad), self.assertRaises(ValueError):
                plan_history(self.third | {INDEX: bad, REPORT: manifest(forged)}, self.clean, C, D)
        for bad in (
            {k: v for k, v in self.third.items() if k != REPORT},
            self.third | {INDEX: index + b" "},
            self.third | {"assets/" + COMMON: b"changed"},
            self.third | {"assets/" + CSS: b"changed"},
            {k: v for k, v in self.third.items() if k != "assets/" + CSS},
        ):
            with self.assertRaises(ValueError):
                plan_history(bad, self.clean, C, D)

    def test_previous_receipt_accepts_only_the_packager_insertion(self):
        original = tree("c", RETURN)
        clean = sha256(original[INDEX]).hexdigest()
        actual = sha256(self.third[INDEX]).hexdigest()
        self.assertEqual(verify_previous_index(original, C, clean), clean)
        self.assertEqual(verify_previous_index(self.third, C, actual), actual)
        self.assertEqual(verify_previous_index(self.third, C, clean), actual)
        for files, commit, digest in (
            (original, C, actual),
            (self.third, C, "invalid"),
            (self.third, B, actual),
            (self.third, C, sha256(tree("b")[INDEX]).hexdigest()),
        ):
            with self.subTest(commit=commit, digest=digest), self.assertRaises(ValueError):
                verify_previous_index(files, commit, digest)
        report = json.loads(self.third[REPORT])
        for index in (self.third[INDEX] + b" ", self.third[INDEX].replace(b"<meta", b" <meta")):
            forged = report | {"currentIndexSha256": sha256(index).hexdigest()}
            with self.assertRaises(ValueError):
                verify_previous_index(self.third | {INDEX: index, REPORT: manifest(forged)}, C, clean)

    def test_previous_manifest_schema_and_duplicates(self):
        raw = self.third[REPORT]
        report = json.loads(raw)
        for bad in (
            b"\xff",
            b"[]",
            b"{",
            raw.replace(b'"format":', b'"format": 1, "format":', 1),
            raw.replace(b'"name":', b'"name": "x", "name":', 1),
            *(manifest({k: v for k, v in report.items() if k != key}) for key in report),
        ):
            with self.assertRaises(ValueError):
                plan_history(self.third | {REPORT: bad}, self.clean, C, D)
        for changes in (
            {"format": True},
            {"format": 1.0},
            {"commit": B},
            {"previousCommit": C},
            {"previousCommit": "B" * 40},
            {"previousIndexSha256": "X" * 64},
            {"currentIndexSha256": "0" * 64},
            {"extra": []},
            {"shared": report["shared"][:-1]},
            {"shared": report["retained"]},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                plan_history(self.third | {REPORT: manifest(report | changes)}, self.clean, C, D)
        for key in ("retained", "shared"):
            rows = report[key]
            for bad in (
                None,
                {},
                [None],
                rows[::-1],
                rows + rows[:1],
                *(
                    [rows[0] | change, *rows[1:]]
                    for change in (
                        {"name": "assets/" + COMMON},
                        {"extra": 1},
                        {"bytes": rows[0]["bytes"] + 1},
                        {"sha256": "0" * 64},
                    )
                ),
                [r | {"bytes": float(r["bytes"])} for r in rows],
            ):
                with self.subTest(group=key, rows=bad), self.assertRaises(ValueError):
                    plan_history(self.third | {REPORT: manifest(report | {key: bad})}, self.clean, C, D)
        bad = [r | {"bytes": True} if r["name"] == FONT else r for r in report["shared"]]
        with self.assertRaises(ValueError):
            plan_history(self.third | {REPORT: manifest(report | {"shared": bad})}, self.clean, C, D)

    def test_previous_history_constraints(self):
        report = json.loads(self.third[REPORT])
        newest, oldest = report["assetHistory"]
        active = sorted([entry("c"), COMMON, FONT, RETURN])
        for groups in (
            None,
            {},
            [],
            [newest],
            [newest, []],
            [newest, None],
            [newest, oldest, [COMMON], [FONT]],
            [newest, oldest, active],
            [newest, oldest, oldest],
            [newest, oldest, ["Missing-00000000.js"]],
            [newest, oldest, [{}]],
            [newest[::-1], oldest],
            [sorted(newest * 2), oldest],
            [oldest, newest],  # RETURN is shared only with the immediate predecessor.
        ):
            prior = self.third | {REPORT: manifest(report | {"assetHistory": groups})}
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                plan_history(prior, self.clean, C, D)

    def test_exact_staged_manifest_and_prior_index_binding(self):
        report = json.loads(self.staged[REPORT])
        actual = sha256(self.third[INDEX]).hexdigest()
        clean = sha256(tree("c", RETURN)[INDEX]).hexdigest()
        self.assertEqual(report["previousIndexSha256"], actual)
        self.assertNotEqual(actual, clean)
        verify_staged(self.third, self.clean, self.staged, C, D)
        for changes in (
            {"previousIndexSha256": clean},
            {"previousCommit": B},
            {"commit": C},
            {"currentIndexSha256": "0" * 64},
            {"format": True},
            {"extra": []},
            {"retained": report["retained"][1:]},
            {"shared": report["shared"][::-1]},
            {"assetHistory": report["assetHistory"][::-1]},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                verify_staged(
                    self.third, self.clean, self.staged | {REPORT: manifest(report | changes)}, C, D
                )
        changed = self.staged[INDEX].replace(D.encode(), B.encode())
        forged = report | {"currentIndexSha256": sha256(changed).hexdigest()}
        with self.assertRaises(ValueError):
            verify_staged(
                self.third, self.clean, self.staged | {INDEX: changed, REPORT: manifest(forged)}, C, D
            )

    def test_staged_every_file_is_bound(self):
        for path, body in self.staged.items():
            for replacement in (None, body + b" "):
                bad = self.staged.copy()
                if replacement is None:
                    del bad[path]
                else:
                    bad[path] = replacement
                with self.subTest(path=path, missing=replacement is None), self.assertRaises(ValueError):
                    verify_staged(self.third, self.clean, bad, C, D)
        for path in ("other.js", "assets/other-12345678.js", "assets/" + COMMON + ".br"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                verify_staged(self.third, self.clean, self.staged | {path: b"extra"}, C, D)

    def test_old_encoding_omission_requires_prior_audit(self):
        path = "assets/" + CSS + ".br"
        damaged = self.third | {path: b"invalid"}
        staged = stock(damaged, self.clean, C, D)
        self.assertNotIn(path, staged)
        with self.assertRaises(ValueError):
            verify_staged(damaged, self.clean, staged, C, D)
        filtered = {name: body for name, body in damaged.items() if name != path}
        verify_staged(filtered, self.clean, staged, C, D)


if __name__ == "__main__":
    unittest.main()
