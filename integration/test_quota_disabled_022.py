"""INT-100 controls must detect retained quota, duplicate identity checks and late events."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

from message_states import unique
import quota_disabled_022 as driver
import quota_disabled_022_results as results
from scripts.build.common import digest


class DisabledQuota(unittest.TestCase):
    def setUp(self):
        self.document = json.loads(results.DOC.read_bytes(), object_pairs_hook=unique)
        attempts = self.document["attempts"]
        self.source = attempts["source"]["cases"]
        self.ui = attempts["browser"]["cases"]

    def test_input_binding(self):
        record = self.document["inputs"]
        public = json.loads(driver.base.MATRIX.read_bytes())
        self.assertEqual(record["main"], public["branches"]["main"]["commit"])
        self.assertEqual(record["run"], public["groups"]["A"]["run"])
        self.assertEqual(record["web"], public["groups"]["A"]["frontendSha256"])
        self.assertEqual(record["runner"], digest(Path(driver.__file__)))
        self.assertEqual(self.document["sharedRunner"], digest(Path(driver.base.__file__)))
        self.assertIs(self.document["backendTested"], False)
        for key, fixture in driver.CASES.items():
            record = self.document["attempts"][key]
            self.assertEqual(record["fixture"], digest(Path(driver.__file__).with_name(fixture)))
        self.assertEqual(results.source_cases(self.source), self.source)
        self.assertEqual(results.browser_cases(self.ui), self.ui)

    def test_old_cache_and_late_responses(self):
        for index, key, value in (
            (0, "expired", []),
            (1, "expired", [200]),
            (2, "h064", [-30000, 0, 350, 30000]),
            (3, "cancelled", False),
            (4, "expired", [200]),
        ):
            rows = deepcopy(self.source)
            rows[index][key] = value
            with self.assertRaises(ValueError):
                results.source_cases(rows)
        self.source[0]["states"][-1][2] = 1
        with self.assertRaises(ValueError):
            results.source_cases(self.source)

    def test_hidden_until_identity_receipt(self):
        for key, name, value in (
            ("checking", "value", True),
            ("checking", "login", True),
            ("duplicate", "expired", 1),
            ("duplicate", "checks", 2),
            ("final", "login", False),
        ):
            changed = deepcopy(self.ui)
            changed[0][key][name] = value
            with self.assertRaises(ValueError):
                results.browser_cases(changed)

    def test_reject_control_substitution_or_unexpected_payload(self):
        for replacement in (
            dict(self.ui[1], stale=self.ui[0]["checking"]),
            dict(self.ui[1], responses=[401]),
            dict(self.ui[1], unexpected=False),
            dict(self.ui[1], extra="private"),
        ):
            with self.assertRaises(ValueError):
                results.browser_cases([self.ui[0], replacement, self.ui[2]])
        with self.assertRaises(ValueError):
            results.browser_cases(self.ui[:-1])
