"""Only identical programs and drivers may be grouped within a Web increment."""

from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

import frontend_increment as inc


class Increment(unittest.TestCase):
    def test_original_receipts(self):
        _, receipt = inc.reviewed("008")
        self.assertEqual(receipt["batch"], "7f234386af5246a787172b059a2b4fe1")
        self.assertEqual({v["frontendFiles"] for v in receipt["groups"].values()}, {281})
        self.assertEqual(inc.reviewed("009")[1]["batch"], "379405bc89bb4cb18ccf9836a9aca5b5")
        with patch.dict(inc.RECORDS, {"008": inc.RECORDS["009"]}), self.assertRaises(ValueError):
            inc.reviewed("008")
        with self.assertRaises(ValueError):
            inc.reviewed("007")

    def test_exact_subset(self):
        inc.verify_names(inc.SUITES, "initial")
        inc.verify_names(inc.SUITES[::-1], "initial")
        inc.verify_names(["roles"], "repeat")
        for names, mode in [
            (inc.SUITES[:-1], "initial"),
            (inc.SUITES + ("roles",), "initial"),
            (("roles", "roles"), "repeat"),
            (("soak",), "repeat"),
            (("terminal",), "adapted"),
        ]:
            with self.assertRaises(ValueError):
                inc.verify_names(names, mode)

    def test_capture_separation(self):
        rows = {k: {"terminal_browser": {"exit": 1}} for k in ("firefox", "webkit")}
        inc.check_retests(rows)
        extra = rows | {"webkit-close1": {}, "webkit-close2": {}, "firefox-paste": {}}
        inc.check_retests(extra)
        for name in rows:
            revised = deepcopy(extra)
            revised[name]["terminal_browser"]["exit"] = 0
            with self.assertRaises(ValueError):
                inc.check_retests(revised)
        extra.pop("webkit-close1")
        with self.assertRaises(ValueError):
            inc.check_retests(extra)

    def test_disagreement_of_budgets_and_double_count(self):
        for builds in [((dict(run="x"), 1), (dict(run="x"), 1)), ((dict(run="x"), 1), (dict(run="y"), 2))]:
            with (
                patch.object(inc, "check", side_effect=builds),
                self.assertRaisesRegex(ValueError, "Different frontend reports"),
            ):
                inc.engineering([Path("B"), Path("D")], "008")
        with self.assertRaises(ValueError):
            inc.engineering([], "009")
