"""Offline control tests for the 022 A quota receipts."""

import json
from pathlib import Path
import unittest

from message_states import unique
import quota_original_022 as driver
import quota_original_022_results as results
from scripts.build.common import digest


class OriginalQuota(unittest.TestCase):
    def setUp(self):
        self.document = json.loads(results.DOC.read_bytes(), object_pairs_hook=unique)
        self.attempts = self.document["attempts"]
        self.cases = self.attempts["source"]["cases"]
        self.raw = [{k: v for k, v in c.items() if k != "failed"} for c in self.cases]

    def test_frozen_receipts(self):
        info = json.loads(driver.MATRIX.read_bytes())
        inputs = self.document["inputs"]
        self.assertEqual(inputs["batch"], info["batch"])
        self.assertEqual(inputs["main"], info["branches"]["main"]["commit"])
        self.assertEqual(inputs["web"], info["groups"]["A"]["frontendSha256"])
        self.assertEqual(inputs["run"], info["groups"]["A"]["run"])
        self.assertEqual(inputs["runner"], digest(Path(driver.__file__)))
        for case, file in (driver.CASES | results.resume.JOBS).items():
            self.assertEqual(self.attempts[case]["fixture"], digest(Path(driver.__file__).with_name(file)))
        self.assertEqual(len({r["attempt"] for r in self.attempts.values()}), 3)
        self.assertEqual(results.measurements(self.raw), self.cases)
        self.assertEqual(self.document["sourceCases"], len(results.NAMES))
        self.assertEqual(self.document["sourceFailed"], 4)
        self.assertEqual(self.document["chromiumFailed"], 2)
        self.assertEqual(self.document["exit"], 1)
        self.assertEqual(
            {r["name"] for r in self.cases if r["failed"]},
            {"persistent-headers", "persistent-body", "disconnect-backoff", "late-early-success"},
        )

    def test_retry_is_not_a_new_business_read(self):
        row = self.raw[4]
        self.assertEqual(results.source(row, row["name"])["failed"], ["retry-limit"])
        limited = dict(row, h064=[0, 350, 30000])
        self.assertEqual(results.source(limited, row["name"])["failed"], [])
        third = dict(row, h064=[0, 350, 1050, 30000])
        self.assertEqual(results.source(third, row["name"])["failed"], ["retry-limit"])
        for changed in (dict(limited, business=[0, 350, 30000]), dict(limited, h064=[0, 12000, 30000])):
            with self.assertRaises(ValueError):
                results.source(changed, row["name"])

    def test_reject_omissions_stale_overwrite_and_unproven_abort(self):
        with self.assertRaises(ValueError):
            results.measurements(self.raw[:-1])
        with self.assertRaises(ValueError):
            results.measurements([self.raw[0], *self.raw[:-1]])
        row = self.raw[-1]
        for changed in (
            dict(row, transportAborted=False),
            dict(row, unexpected=False),
            dict(row, samples=[*row["samples"][:-1], [30100, 2, False]]),
            dict(row, h070=[-30000, 30000]),
        ):
            with self.assertRaises(ValueError):
                results.source(changed, row["name"])

    def test_restart_after_reconnect_is_timed_from_first_read(self):
        row = self.attempts["resume"]["observed"]
        for delta, failures in ((29999, ["new-read-before-30s"]), (30000, [])):
            row["routes"][1] = row["routes"][0] + delta
            row["events"][1]["started"] = row["events"][0]["started"] + delta
            self.assertEqual(results.browser(row, True)["failed"], failures)

    def test_reconnect_evidence(self):
        for key in ("browser", "resume"):
            attempt = self.attempts[key]
            observed = attempt["observed"]
            self.assertEqual(results.browser(observed, key == "resume")["elapsedMs"], attempt["elapsedMs"])
            self.assertEqual(attempt["failed"], ["new-read-before-30s"])
            for bad in (
                dict(observed, commands=1),
                dict(observed, draft=False),
                dict(observed, extra="private"),
            ):
                with self.assertRaises(ValueError):
                    results.browser(bad, key == "resume")
        with self.assertRaises(ValueError):
            results.browser(dict(self.attempts["browser"]["observed"], failed=[[1, 1]]), False)
        restored = self.attempts["resume"]["observed"]
        for bad in (dict(restored, replaced=False), dict(restored, sockets=[1, 2])):
            with self.assertRaises(ValueError):
                results.browser(bad, True)
        restored["events"][0]["aborted"] = restored["events"][1]["started"]
        with self.assertRaises(ValueError):
            results.browser(restored, True)
