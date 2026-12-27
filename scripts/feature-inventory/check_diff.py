"""Local regression tests. All synthetic Git objects live in a temporary bare repository."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import diff

P = "frontend/src/example.vue"
D = "docs/feature-inventory/domains/F01.psv"
A, B, C = "F01-001", "F01-002", "F01-003"


def entry(key, title):
    return "|".join([key, title] + ["-"] * (len(diff.FIELDS) - 2))


class TestDiff(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.repo = self.root / "objects.git"
        subprocess.run(["git", "init", "-q", "--bare", self.repo], check=True)
        self.catalog = entry(A, "一") + "\n" + entry(B, "二")
        self.ledger = SimpleNamespace(
            anchors={P: {2: {A}, 5: {B}}},
            ranges={P: {2: {B}, 3: {B}, 5: {B}}},
            ignored={P: {4: ("历史", "需人工复核")}},
            by_file={P: [SimpleNamespace(start=1, end=3, ids={C}, kind="fn", note="")]},
            files={P: ("共享", "F01", "合成样本")},
        )

    def object(self, *args, data=b""):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=fixture@example.invalid", *args],
            cwd=self.repo,
            input=data,
        ).strip()

    def revision(self, files):
        def make(items):
            tree = []
            for name, value in items.items():
                if isinstance(value, dict):
                    mode, kind, digest = b"040000", b"tree", make(value)
                else:
                    mode, data = value if isinstance(value, tuple) else (b"100644", value)
                    kind, digest = b"blob", self.object("hash-object", "-w", "--stdin", data=data)
                tree.append(b" ".join([mode, kind, digest]) + b"\t" + name.encode() + b"\0")
            return self.object("mktree", "-z", data=b"".join(tree))

        root = {}
        for path, content in files.items():
            *parts, name = path.split("/")
            folder = root
            for part in parts:
                folder = folder.setdefault(part, {})
            folder[name] = content
        return self.object("commit-tree", make(root), "-m", "fixture").decode()

    def compare(self, before, after, primary=None):
        return diff.compare(
            self.repo, before, after, diff.tree(self.repo, primary or before), lambda: self.ledger
        )

    def test_no_change_and_inventory_only(self):
        base = self.revision({P: b"x"})
        updated = self.revision({P: b"x", D: self.catalog.encode(), "scripts/feature-inventory/diff.py": b""})
        self.assertEqual(self.compare(base, base)["files"], [])
        result = self.compare(base, updated)
        self.assertEqual(result["files"], [])
        self.assertEqual(result["inventory_paths"], [D, "scripts/feature-inventory/diff.py"])
        with self.assertRaises(ValueError):
            diff.previous_rows(self.repo, base)

    def test_mixed_hunks_and_shared_mapping(self):
        base = self.revision({P: b"a\nb\nc\nd\ne\n"})
        updated = self.revision({P: b"a\nnew\nc\ne\n", "new file\t[*]": b"new"})
        result = self.compare(base, updated)
        self.assertEqual(result["counts"], {"added": 1, "modified": 1})
        self.assertEqual(result["affected_ids"], [A, B])
        self.assertEqual(result["candidate_ids"], [C])
        first, second = result["files"][0]["hunks"]
        self.assertEqual((first["references"], first["bindings"]), ([A], [B]))
        self.assertEqual((second["old"], second["new"]), ([4, 1], [3, 0]))
        self.assertEqual(second["exclusions"][0]["kind"], "历史")
        self.assertEqual(result["files"][1]["hunks"][0]["new"], [1, 1])
        deleted = self.compare(base, self.revision({}))
        self.assertEqual(deleted["counts"], {"deleted": 1})
        self.assertEqual(deleted["affected_ids"], [A, B, C])
        self.assertEqual(deleted["files"][0]["hunks"][0]["old"], [1, 5])
        divergent = self.compare(base, updated, updated)
        self.assertEqual(divergent["affected_ids"], [])
        self.assertEqual(divergent["candidate_ids"], [A, B, C])

    def test_insertion_is_a_candidate_not_a_replacement(self):
        old = b"a\nb\nc\nd\ne\n"
        base = self.revision({P: old})
        for at in (0, 2, 5):
            with self.subTest(at=at):
                updated = self.revision({P: old[: at * 2] + b"new\n" + old[at * 2 :]})
                result = self.compare(base, updated)
                f = result["files"][0]
                self.assertEqual(f["hunks"][0]["old"], [at, 0])
                self.assertEqual(result["affected_ids"], [])
                self.assertEqual(bool(f["relocate_exclusions"]), at < 4)
                self.assertEqual(B in f["relocate_ids"], at < 5)
                if at == 2:
                    self.assertEqual(f["candidate_ids"], [A, B, C])

    def test_binary_and_mode_only_changes(self):
        old = self.revision({P: b"\0binary"})
        for version in (b"\0changed", (b"100755", b"\0binary")):
            result = self.compare(old, self.revision({P: version}))
            self.assertEqual(result["files"][0]["hunks"], [])
            self.assertEqual(result["candidate_ids"], [A, B, C])

    def test_review_matches_only_this_pair_and_never_waives_renumbering(self):
        old = {A: entry(A, "一").split("|"), B: entry(B, "二").split("|")}
        new = {**old, A: entry(A, "新版一").split("|")}
        checks = {A: (diff.row_pair_digest(old[A], new[A]), "同一个动作在当前界面中调整了名称")}
        result = diff.id_diff(old, new, checks)
        self.assertFalse(result["blocked"])
        self.assertEqual(result["possible_reuse"], [A])
        self.assertEqual(result["reviewed"], {A: checks[A][1]})
        self.assertTrue(diff.id_diff(old, {A: new[A]}, checks)["blocked"])
        self.assertTrue(diff.id_diff(old, dict(reversed(new.items())), checks)["blocked"])
        self.assertTrue(diff.id_diff(new, old, checks)["blocked"])
        new[A][2] = "又调整了流程"
        self.assertEqual(diff.id_diff(old, new, checks)["unreviewed"], [A])
        swapped = {A: entry(A, "二").split("|"), B: entry(B, "一").split("|")}
        checks = {k: (diff.row_pair_digest(old[k], swapped[k]), "不应放过编号互换") for k in old}
        self.assertTrue(diff.id_diff(old, swapped, checks)["blocked"])

    def test_previous_and_strict_exit(self):
        base = self.revision({D: self.catalog.encode()})
        path = self.root / D
        path.parent.mkdir(parents=True)
        args = SimpleNamespace(main_ref=None, rust_ref=None, previous=base)
        for text, blocked in (
            (self.catalog, False),
            (self.catalog + "\n" + entry(C, "三"), False),
            (self.catalog.replace("一|-", "一|完善描述"), False),
            (entry(B, "二"), True),
            (entry(A, "二") + "\n" + entry(B, "一"), True),
            (entry(B, "二") + "\n" + entry(A, "一"), True),
        ):
            with self.subTest(text=text):
                path.write_text(text, encoding="utf-8")
                report = diff.run(args, self.repo, {"main": base, "rust": base}, path.parents[1])
                check = report["catalog"]
                self.assertEqual(check["blocked"], blocked)
                if check["possible_reuse"]:
                    self.assertEqual(len(check["possible_renumbering"]), 2)
                with (
                    patch.object(diff, "run", return_value=report),
                    patch.object(diff, "WORK", self.root),
                    patch.object(diff, "ROOT", self.root),
                    redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(diff.main(["--previous", base, "--strict-ids"]), int(blocked))
                self.assertEqual(json.loads((self.root / "diff.json").read_text())["catalog"], check)


if __name__ == "__main__":
    unittest.main()
