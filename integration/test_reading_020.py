"""Keep the legacy counterexample distinct from an incomplete or forged TAP result."""

from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import reading_020_evidence as audit
from reading_020 import NAMES, decode

MISS = """  error: '{"value":1,"x":267,"y":64,"clear":false,"hit":false}'
  code: 'ERR_ASSERTION'
    jumpAtEdge (fixture)
"""


class ReadingChecks(unittest.TestCase):
    def setUp(self):
        self.log = "\n".join(
            [f"ok {i} - {name}" for i, name in enumerate(NAMES, 1)]
            + ["1..14", "# tests 14", "# pass 14", "# fail 0", "# cancelled 0", "# skipped 0", "# todo 0"]
        )
        self.old = self.log.replace("pass 14", "pass 8").replace("fail 0", "fail 6")
        for i in range(9, 15):
            title = f"ok {i} - {NAMES[i - 1]}\n"
            self.old = self.old.replace(title, "not " + title + MISS)

    def test_old_failure_requires_nonzero_exit(self):
        self.assertEqual(decode(self.log, 0)["pass"], 14)
        log = (
            self.log.replace("ok 9 -", "not ok 9 -").replace("pass 14", "pass 13").replace("fail 0", "fail 1")
        )
        self.assertEqual(decode(log, 1)["failedTests"], [9])
        with self.assertRaises(ValueError):
            decode(log, 0)

    def test_changed_title_duplicate_truncated_or_skipped(self):
        for wrong in (
            self.log.replace(NAMES[1], NAMES[0]),
            self.log + "\n# pass 14",
            self.log.replace("ok 1 -", "ok 2 -"),
            self.log.rsplit("\n", 1)[0],
            self.log.replace("pass 14", "pass 13").replace("skipped 0", "skipped 1"),
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                decode(wrong, 0)

    def test_each_failed_control_requires_its_own_edge_assertion(self):
        self.assertTrue(audit.matches("019", decode(self.old, 1), self.old))
        self.assertFalse(audit.matches("019", decode(self.log, 0), self.log))
        self.assertTrue(audit.matches("020", decode(self.log, 0), self.log))
        self.assertFalse(audit.matches("020", decode(self.old, 1), self.old))
        for wrong in (
            self.old.replace(MISS, "", 1),
            self.old.replace(MISS, "", 1).replace(MISS, MISS * 2, 1),
            self.old.replace("jumpAtEdge", "otherAssertion", 1),
            self.old.replace('"x":267', '"x":320', 1),
            self.old.replace('"value":1', '"value":99', 1),
            self.old.replace("not ok 9 -", "ok 9 -").replace("ok 8 -", "not ok 8 -"),
        ):
            with self.subTest(wrong=wrong):
                self.assertFalse(audit.matches("019", decode(wrong, 1), wrong))

    def test_attempt_must_be_distinct_and_bound_to_original_probe(self):
        proof = {"run": "job", "frontendSha256": "a" * 64}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "inputs.json"
            identity = dict(
                attempt="1" * 32,
                candidate="019",
                batch=audit.CANDIDATES["019"],
                group="B",
                run=proof["run"],
                web=proof["frontendSha256"],
                product=audit.pins("019")[audit.FE],
                fixture=audit.pins("020")[audit.FE],
                driver=audit.digest(Path(audit.__file__).with_name("reading_020.py")),
                script=audit.HASH,
            )
            index = dict(identity, engines=audit.ENGINES, tests=NAMES)
            attempts = set()
            path.write_text(json.dumps(index))
            self.assertEqual(audit.identity(root, "019", "B", proof, attempts), identity)
            with self.assertRaisesRegex(ValueError, "Repeated attempt"):
                audit.identity(root, "019", "B", proof, attempts)
            path.write_text(json.dumps(dict(index, script="a" * 64)))
            with self.assertRaisesRegex(ValueError, "Changed probe"):
                audit.identity(root, "019", "B", proof, set())

    def test_unexpected_outcomes_keep_all_rows_and_fail_export(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "published"
            (root / "matrix/.local/matrix").mkdir(parents=True)
            (root / "matrix/versions.json").write_text("{}")
            (root / "matrix/.local/matrix/freeze.json").write_text("{}")
            identity = {"candidate": "020", "group": "D"}
            records = []
            for engine, code in zip(audit.ENGINES, (1, 0, 1), strict=True):
                log = root / f"{engine}.log"
                content = self.old if code else self.log
                log.write_text(content)
                row = dict(
                    identity,
                    engine=engine,
                    log=audit.digest(log),
                    exit=code,
                    state="failed" if code else "passed",
                    stats=decode(content, code),
                )
                records.append(json.dumps(row))
            (root / "results.jsonl").write_text("\n".join(records))
            with patch.object(audit, "identity", return_value=identity):
                rows, differences = audit.collect(root, "020", "D", {}, set())
            self.assertEqual(differences, ["020 D chromium", "020 D webkit"])
            with (
                patch.object(audit, "evidence", return_value=({}, rows, differences)),
                redirect_stderr(StringIO()),
            ):
                self.assertEqual(audit.export(root, root, target), 1)
            saved = [json.loads(line) for line in (target / "reading.jsonl").read_text().splitlines()]
            self.assertEqual(saved, rows)
            self.assertEqual([len(r["missed"]) for r in saved], [6, 0, 6])
