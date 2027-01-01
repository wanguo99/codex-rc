"""Check observer boundaries without starting a browser or loading private records."""

from pathlib import Path
import unittest
from unittest.mock import patch

import quota_navigation_results as reader


class Navigation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = reader.read(reader.DOC / "quota-navigation.json")
        cls.current = {item["case"]: item for item in cls.data["runs"]["A"]["rows"]}

    def test_locked_inputs(self):
        nav = reader.nav
        self.assertEqual(self.data["observer"], reader.digest(Path(nav.__file__)))
        self.assertEqual(self.data["reader"], reader.digest(Path(reader.__file__)))
        self.assertEqual(self.data["pins"], reader.read_pins(nav.PINS))
        self.assertEqual({k: v["original"] for k, v in self.data["fixtures"].items()}, nav.history.FIXTURES)
        self.assertEqual([len(self.data["runs"][r]["rows"]) for r in reader.HISTORY], [20, 2, 4])
        with self.assertRaises(ValueError):
            nav.replace("duplicate duplicate", "duplicate", "unknown")

    def test_stale_and_denied_requests_do_not_satisfy_a_fresh_200(self):
        records = [
            [1, 1, "request", 1, "H064"],
            [3, 1, "response", 1, 200],
            [4, 1, "request", 2, "H045"],
            [6, 1, "response", 2, 401],
            [6, 1, "request", 3, "H067"],
            [7, 1, "response", 3, 200],
            [8, 2, "request", 4, "H064"],
            [9, 2, "response", 4, 200],
        ]
        self.assertEqual(reader.received(records, 2), {"H067": [3, 5]})

    def test_hold_is_not_a_browser_response(self):
        item = self.current["nav-hold"]
        self.assertEqual([k for k, t in item["wire"]], ["headers"])
        self.assertEqual(item["timing"]["reloads"], 0)
        self.assertNotIn("limitsHeaders", item["counters"])
        with self.assertRaises(ValueError):
            reader.observe(
                "nav-hold",
                item["page"],
                item["wire"],
                item["counters"] | dict(limitsHeaders=200),
                item["timing"],
            )

    def test_only_the_prefix_input_sends_a_last_byte(self):
        item = self.current["nav-prefix"]
        keys = [k for k, t in item["wire"]]
        self.assertEqual(keys, ["headers", "prefix", "document", "last", "sent204"])
        for bad in [item["wire"][1:], item["wire"][::-1]]:
            with self.assertRaises(ValueError):
                reader.observe("nav-prefix", item["page"], bad, item["counters"], item["timing"])

    def test_an_old_request_or_an_incomplete_navigation_cannot_unlock_reload(self):
        item = self.current["nav-wait"]
        for key in ("requestfailed", "limits", "targets", "settled", "control", "operations"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                reader.observe(
                    "nav-wait",
                    [r for r in item["page"] if r[0] != key],
                    item["wire"],
                    item["counters"],
                    item["timing"],
                )

    def test_one_credential_free_probe_and_one_204_are_required(self):
        item = self.current["nav-wait"]
        self.assertTrue(item["navigationOnly"])
        self.assertEqual(item["state"], "extra-check-failed")
        with patch.object(reader.replay_refresh, "blank_result", return_value=True):

            def verify(timing, page):
                return reader.navigation_receipt(
                    dict(installed=2, freshPendingRequests=1), {"timing": timing}, page, item["wire"]
                )

            self.assertTrue(verify(item["timing"], item["page"]))
            for n in (0, True, 2):
                self.assertFalse(verify(item["timing"] | dict(entryReads=n), item["page"]))
            for key in ("response204", "requestfailed", "secondRequest"):
                self.assertFalse(verify(item["timing"], [r for r in item["page"] if r[0] != key]))
