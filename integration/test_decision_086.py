"""Independent checks of duplicate uploads, failed service shutdown and preserved parser failures."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

import decision_086_results as results
from scripts.build.common import digest


class DuplicateUploadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = results.common.load(results.PATH) | results.common.load(results.ASYNC_PATH)

    def test_every_terminal_observation(self):
        runs = results.RUNS | results.ASYNC
        matrix = results.common.load(results.PATH.with_name("matrix.json"))
        pins = results.first.service.fixed("019")
        self.assertEqual(set(runs), set(self.data))
        self.assertEqual(len(set(d["attempt"] for d in self.data.values())), len(runs))
        for name, module in runs.items():
            data = self.data[name]
            self.assertEqual(data["driver"], digest(Path(module.__file__)))
            self.assertEqual(data["batch"], matrix["batch"])
            self.assertEqual(data["pins"], pins)
            keys = [(g, case) for g in module.PINS["019"][2] for case in module.CASES]
            self.assertEqual([(r["group"], r["case"]) for r in data["rows"]], keys)
            for row in data["rows"]:
                group, case = row["group"], row["case"]
                proof = matrix["groups"][group]
                self.assertEqual(row["binary"], proof["binarySha256"])
                self.assertEqual(row["run"], proof["run"])
                sha, obs = results.checked_trace(module, row)
                self.assertEqual(sha, row["stdout"])
                if obs is None:
                    self.assertEqual(row["state"], "failed")
                    self.assertEqual(row["stderr"], results.SHUTDOWN_FAILURES[module])
                    self.assertNotIn("observed", row)
                elif obs == "JSONDecodeError":
                    self.assertEqual(row["state"], "tool-error")
                    self.assertNotIn("observed", row)
                else:
                    results.exact(row["observed"], obs)
                    self.assertEqual(
                        row["state"], "passed" if module.conforms(case, group, obs) else "difference"
                    )

    def test_lost_reply_is_not_a_success_or_a_second_write(self):
        row = self.data["first"]["rows"][0]
        self.assertEqual(row["state"], "difference")
        marker = row["observed"]["rows"][-1]
        self.assertEqual((marker["first"], marker["retry"]), (0, 429))
        self.assertEqual(marker["before"], marker["after"])
        self.assertEqual(marker["final"], marker["after"])
        self.assertNotEqual(marker, results.first.expected("lost", marker["writes"]))

    def test_repeated_offset_changed_file_and_fake_success_rejected(self):
        original = self.data["first"]["rows"][0]
        for field, replacement in (
            ("writes", [[0, 65536, 65536], [0, 65536, 65536]]),
            ("writes", [[0, 131072, 131071]]),
            ("first", 201),
            ("dropAfterRename", False),
            ("sameFile", False),
            ("sameRequest", 1),
            ("contentSha256", "f" * 64),
            ("start", 1),
            ("after", [2, 2, 2, 2, 0, 1]),
            ("private", "unexpected"),
        ):
            row = deepcopy(original)
            item = row["observed"]["rows"][-1]
            item[field] = replacement
            row["trace"][4] = "INT086 " + json.dumps(item, separators=(",", ":"))
            with self.subTest(field=field), self.assertRaises(ValueError):
                results.checked_trace(results.first, row)

    def test_extra_response_invalidates_shutdown_result(self):
        row = deepcopy(self.data["async"]["rows"][0])
        row["trace"].insert(-1, "INT086 shutdown 1 0 0 0 0 0")
        with self.assertRaises(ValueError):
            results.checked_trace(results.nonblocking, row)

    def test_shutdown_replay_preserves_actual_input(self):
        previous = self.data["drain"]["rows"][0]
        replay = self.data["async"]["rows"][0]
        self.assertEqual(previous["fixtures"]["observe.py"], replay["fixtures"]["observe.py"])
        self.assertEqual(previous["fixtures"]["reconcile_state.py"], replay["fixtures"]["reconcile_state.py"])
        self.assertEqual(previous["trace"][4], "INT086 shutdown 1 1 1 1 1 1")
        self.assertEqual(replay["trace"][4], "INT086 shutdown 1 0 0 0 0 0")
        self.assertEqual(
            self.data["drain"]["rows"][1]["fixtures"]["drain.py"],
            self.data["recheck"]["rows"][0]["fixtures"]["drain.py"],
        )
