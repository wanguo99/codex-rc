"""Ensure failed FE13 invocations stay visible across later successful runs."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from archive_results import compact, publish


class Archive(unittest.TestCase):
    def setUp(self):
        sandbox = TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        self.summary = dict(exit=1, requireAll=False, groups={"B": dict(expected=2556, present=1)})
        self.c = dict(job="fixture-python-webkit", engine="webkit", group="B", line=1)
        run = dict(
            record="run", group="B", selected=1, received=1, resultsSha256="1" * 64, snapshotSha256="a" * 64
        )
        attempt = dict(record="attempt", rawSha256="2" * 64, logSha256="4" * 64, **self.c)
        self.rows = [
            dict(record="summary", **self.summary),
            dict(run, run=1, failures=1),
            dict(
                attempt, run=1, status="failed", reason="capture", failure="timeout", private="do not export"
            ),
            dict(run, run=2, failures=0),
            dict(attempt, run=2, status="observed", matched=[0], reason=None, version="27.2"),
            dict(record="check", run=2, kind="native", w="W01-002", flags=["controlled-text"], **self.c),
            dict(record="input", job=self.c["job"], sources=[dict(labels=["W01-001", "W01-002"])]),
            dict(
                record="pair",
                job=self.c["job"],
                B=dict(latest="observed", attempts=[[1, 1, "failed"], [2, 1, "observed"]]),
            ),
        ]

    def read(self, rows=None):
        path = self.root / "details"
        path.write_text("".join(json.dumps(row) + "\n" for row in (rows or self.rows)))
        return compact(path, self.summary, "B")

    def test_retries_do_not_erase_failures_or_grant_reference_coverage(self):
        info = self.read()
        path = self.root / "results"
        with redirect_stdout(StringIO()):
            publish(path, "B", {}, self.summary, *info, [], True)
        text = (path / "jobs.jsonl").read_text()
        self.assertNotIn("do not export", text)
        a, b = map(json.loads, text.splitlines())
        self.assertNotIn("labels", a)
        self.assertEqual(a["affected"], ["W01-001", "W01-002"])
        self.assertEqual(b["labels"], {"native": ["W01-002"], "controlled-text": ["W01-002"]})
        summary = json.loads((path / "summary.json").read_bytes())
        self.assertEqual(
            (summary["first"], summary["latest"], summary["retryAfterFailure"]),
            ({"failed": 1}, {"observed": 1}, 1),
        )

    def test_no_mixed_or_truncated_runs(self):
        for pos, wrong in [
            (1, dict(failures=0)),
            (1, dict(snapshotSha256="path")),
            (2, dict(run=2)),
            (2, dict(line=2)),
            (2, dict(engine="chromium")),
            (3, dict(group="A")),
            (4, dict(matched=[1])),
            (4, dict(rawSha256="missing")),
            (5, dict(group="A")),
            (5, dict(flags=["unknown"])),
            (5, dict(w="free text")),
            (7, dict(B=dict(latest="observed", attempts=[[2, 1, "observed"]]))),
        ]:
            with self.subTest(pos=pos, wrong=wrong), self.assertRaises(ValueError):
                rows = self.rows.copy()
                rows[pos] = rows[pos] | wrong
                self.read(rows)
        with self.assertRaisesRegex(ValueError, "Check without"):
            self.read(self.rows[:3] + [self.rows[5] | dict(run=1)] + self.rows[3:])
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.read(self.rows[:-1])

    def test_partial_and_retry_lists_are_checked(self):
        info = self.read()
        with self.assertRaisesRegex(ValueError, "Full first"):
            publish(self.root / "out", "B", {}, self.summary, *info, [], False)
        with self.assertRaisesRegex(ValueError, "Retry list"):
            publish(self.root / "out", "B", {}, self.summary, *info, [self.c["job"]], True)


if __name__ == "__main__":
    unittest.main()
