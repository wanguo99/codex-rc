"""Offline regression checks with one synthetic project and two inventory rows."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import comparison as review


class ReviewTest(unittest.TestCase):
    def setUp(self):
        storage = tempfile.TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        self.root = Path(storage.name)
        self.lock = self.root / "source-lock.json"
        self.enterContext(patch.multiple(review, ROOT_DOC=self.root, LOCK=self.lock, DOMAINS={"F01": "示例"}))
        repo = self.root / "demo"
        repo.mkdir()

        def git(*args, data=None):
            return (
                subprocess.check_output(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                    cwd=repo,
                    input=data,
                    env=review.GIT_ENV,
                )
                .decode()
                .strip()
            )

        git("init", "-q")
        blob = git("hash-object", "-w", "--stdin", data=b"alpha\n\nbeta\n")
        tree = git("mktree", data=f"100644 blob {blob}\t[example].rs\n".encode())
        self.sha = git("commit-tree", tree, "-m", "fixture")
        # Worktree content must never be used as a substitute for the pinned blob.
        (repo / "[example].rs").write_text("not the source\n", encoding="utf-8")
        self.rows = [["F01-001", "first"], ["F01-002", "second"]]
        (self.root / "evidence").mkdir()
        (self.root / "reviews").mkdir()
        self.write("projects.psv", f"demo|fixture/demo|{self.sha}|示例|测试范围")
        self.write("evidence/A.psv", "A001|demo|[example].rs:3-3|文件|末行|仅作合成校验")
        self.write(
            "reviews/F01.psv",
            "F01-001|补齐|机制|A001|目前只能读取第一个项目|逐项读取并检查来源行号|给出三个项目并逐个比对\n"
            "F01-002|保留|独立|-|当前已能识别互斥的选项|继续按当前规则逐个核对|同时传入两个选项应失败",
        )
        self.write("focus.psv", "核心联调|读取|F01-001|A001|当前做法|建议|验证")
        self.write("examples.psv", "demo|F01-001|A001|做法|限制")
        review.write_json(self.lock, self.read().snapshot(self.root))

    def read(self):
        return review.Comparison(self.rows)

    def write(self, file, body):
        (self.root / file).write_text(body + "\n", encoding="utf-8")

    def test_check_by_git_object(self):
        result = self.read()
        result.verify()
        result.verify(self.root)
        self.assertEqual(
            result.urls("A001"), [f"https://github.com/fixture/demo/blob/{self.sha}/%5Bexample%5D.rs#L3-L3"]
        )
        self.assertEqual(result.related["F01-002"], ())

    def test_lock_drift(self):
        self.rows[1][1] = "revised"
        with self.assertRaisesRegex(ValueError, "features"):
            self.read().verify()
        self.rows[1][1] = "second"
        self.write("evidence/A.psv", "A001|demo|[example].rs:1-1|文件|首行|仅作合成校验")
        with self.assertRaisesRegex(ValueError, "locations"):
            self.read().verify()

    def test_remote_object_changed_in_lock(self):
        manifest = json.loads(self.lock.read_text(encoding="utf-8"))
        manifest["files"]["demo"]["[example].rs"][0] = "0" * 40
        review.write_json(self.lock, manifest)
        with self.assertRaisesRegex(ValueError, "锁定清单不符"):
            self.read().verify(self.root)

    def test_blank_or_missing_lines(self):
        for lines in ("2-2", "4-4", "3-4"):
            with self.subTest(lines=lines), self.assertRaisesRegex(ValueError, "越界或为空"):
                self.write("evidence/A.psv", f"A001|demo|[example].rs:{lines}|文件|末行|仅作合成校验")
                self.read().snapshot(self.root)

    def test_malformed_locations(self):
        for text in ("../x:1-1", "x:1", "/x:1-1", "a/b:3-1", "x:0-2", "x#L1:2-3"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                review.Location.parse(text)

    def test_missing_repeated_or_unrelated_review(self):
        first, second = (self.root / "reviews/F01.psv").read_text(encoding="utf-8").splitlines()
        for body in (
            first,
            first + "\n" + first,
            first + "\n" + second.replace("独立|-", "独立|A001"),
            first.replace("A001", "A002") + "\n" + second,
            first + "\n" + second.replace("继续按当前规则逐个核对", "逐项读取并检查来源行号"),
        ):
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.write("reviews/F01.psv", body)
                self.read()

    def test_unrelated_example(self):
        self.write("examples.psv", "demo|F01-002|A001|做法|限制")
        with self.assertRaisesRegex(ValueError, "功能与项目示例不符"):
            self.read()

    def test_unrelated_topic(self):
        self.write("focus.psv", "核心联调|读取|F01-002|A001|当前做法|建议|验证")
        with self.assertRaisesRegex(ValueError, "不相关引用"):
            self.read()


if __name__ == "__main__":
    unittest.main()
