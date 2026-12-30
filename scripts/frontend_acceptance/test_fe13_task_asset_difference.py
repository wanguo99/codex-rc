"""Only locally constructed receipts. Never launch a browser or re-run the archived probe."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import fe13_replay as replay
import fe13_task_asset_difference as diagnostic


class PanelDifference(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = replay.catalog(replay.ROOT)

    def sample(self, narrow=False):
        key = "task_assets_pair-case-panel-" + ("narrow-" if narrow else "") + "python-chromium"
        task = self.tasks[key]
        archive = task.groups[0][1][0]
        raw = deepcopy(archive)
        raw.update(backend="python", engine=task.engine, browserVersion="123.0", **self.assets)
        scope = raw["checks"][1]["scope"]
        old = "1" if narrow else "2"
        self.assertIn(old + " 次", scope)
        raw["checks"][1]["scope"] = scope.replace(old + " 次", ("2" if narrow else "1") + " 次")
        return task, archive, raw

    def setUp(self):
        self.assets = dict(
            publicFiles=2, compressedFiles={}, manifestSha256="a" * 64, compressedSha256="b" * 64
        )

    def test_only_the_count_can_differ(self):
        _, archive, sample = self.sample()
        for mutate in (
            lambda doc, c: c.update(scope=c["scope"].replace("1 次", "3 次")),
            lambda doc, c: c.update(scope=c["scope"].replace("未打开", "打开")),
            lambda doc, c: c.update(check="scripts/frontend_acceptance/task_assets_pair.mjs:45"),
            lambda doc, c: c.update(input="touch"),
            lambda doc, c: c["viewport"].update(height=839),
            lambda doc, c: doc["checks"].pop(),
            lambda doc, c: doc["checks"].reverse(),
            lambda doc, c: doc["checks"][2].update(scope="unexpected write"),
            lambda doc, c: doc.update(limits=["changed"]),
            lambda doc, c: doc.update(rejected=True),
        ):
            raw = deepcopy(sample)
            mutate(raw, raw["checks"][1])
            self.assertIsNone(diagnostic.count_change(archive, raw))

    def replay_args(self, *samples):
        root = Path(self.enterContext(TemporaryDirectory()))
        folder = root / ".local/fe13-replay-B-private"
        folder.mkdir(parents=True)
        info = dict(group="B", checkout="c" * 40, **self.assets)
        self.enterContext(patch("fe13_replay_audit.verify", return_value=info))
        self.enterContext(patch.object(diagnostic, "catalog", return_value=self.tasks))
        rows = []
        for task, _, raw in samples:
            data = folder / (task.name + ".jsonl")
            data.write_text(json.dumps(raw) + "\n")
            (folder / (task.name + ".log")).write_text("")
            with patch.object(replay, "capture", return_value=[raw]):
                row = replay.perform(task, folder, self.assets)
            self.assertEqual((row["status"], row["reason"]), ("failed", "different-oracle"))
            rows.append(row)
        snap = replay.snapshot(info, [r["name"] for r in rows])
        (folder / "snapshot.json").write_text(json.dumps(snap))
        results = folder / "results.jsonl"
        results.write_text("".join(json.dumps(r) + "\n" for r in rows))
        finish = dict(exit=1, resultsSha256=replay.file_hash(results), snapshotSha256=replay.digest(snap))
        (folder / "finished.json").write_text(json.dumps(finish))
        args = ["--group", "B", "--commit", info["checkout"], str(folder)]
        return root, data, args

    def test_both_directions_stay_failed_and_file_tampering_is_rejected(self):
        root, data, args = self.replay_args(self.sample(False), self.sample(True))
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(diagnostic.main(args), 1)
        attempts = json.loads(output.getvalue())["attempts"]
        self.assertEqual(
            [r["countOnly"] for r in attempts], [dict(archived=2, observed=1), dict(archived=1, observed=2)]
        )
        self.assertEqual([r["status"] for r in attempts], ["failed", "failed"])
        self.assertNotIn(str(root), output.getvalue())
        data.write_text("{}\n")
        with redirect_stderr(StringIO()), redirect_stdout(StringIO()) as output:
            self.assertEqual(diagnostic.main(args), 2)
            self.assertEqual(output.getvalue(), "")

    def test_release_requires_explicit_selection_and_exact_checks(self):
        key = "task_assets_pair-case-release-narrow-python-chromium"
        task = self.tasks[key]
        archive = task.groups[0][1][0]
        raw = deepcopy(archive)
        raw.update(backend="python", engine=task.engine, browserVersion="123.0", **self.assets)
        check = raw["checks"][2]
        self.assertEqual(check["id"], "W19-471")
        check["scope"] = check["scope"].replace("2 次", "1 次")
        self.assertIsNone(diagnostic.count_change(archive, raw))
        expected = dict(archived=2, observed=1)
        self.assertEqual(diagnostic.count_change(archive, raw, "release"), expected)
        for mutate in (
            lambda c: c[2].update(scope=c[2]["scope"].replace("1 次", "3 次")),
            lambda c: c[2].update(scope=c[2]["scope"].replace("未出现", "出现")),
            lambda c: c[2].update(check="scripts/frontend_acceptance/task_assets_pair.mjs:91"),
            lambda c: c[1].update(scope="changed detail read"),
            lambda c: c[3].update(scope="unexpected write"),
            lambda c: c.pop(1),
        ):
            changed = deepcopy(raw)
            mutate(changed["checks"])
            self.assertIsNone(diagnostic.count_change(archive, changed, "release"))

        _, _, args = self.replay_args((task, archive, raw))
        with redirect_stderr(StringIO()), redirect_stdout(StringIO()) as out:
            self.assertEqual(diagnostic.main(args), 2)
            self.assertEqual(out.getvalue(), "")
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(diagnostic.main(["--case", "release", *args]), 1)
        [attempt] = json.loads(out.getvalue())["attempts"]
        self.assertEqual(attempt["countOnly"], expected)
        self.assertEqual(attempt["status"], "failed")
