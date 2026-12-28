"""Regression evidence must include the actual variant and the three browser outcomes."""

from copy import deepcopy
import unittest

from pair_evidence import ENGINES
from review_focus import FOCUS, focus_index


class FocusEvidence(unittest.TestCase):
    def setUp(self):
        self.source = {
            "rail.mjs": "await check('W24-017.list')\nawait check('W24-017.chat')",
            "settings.mjs": "check(portrait ? 'W24-209' : 'W24-210', visible)",
        }
        self.rows = [
            dict(
                record="focus",
                id=key,
                test=line,
                before=dict.fromkeys(ENGINES, key != "W24-017.chat"),
                panels=dict.fromkeys(ENGINES, True),
                after=dict.fromkeys(ENGINES, True),
            )
            for key, line in (
                ("W24-017.list", "rail.mjs:1"),
                ("W24-017.chat", "rail.mjs:2"),
                ("W24-209", "settings.mjs:1"),
                ("W24-210", "settings.mjs:1"),
            )
        ]

    def test_distinct_inputs_remain_under_one_w(self):
        refs = focus_index(self.rows, self.source)
        self.assertEqual(len(refs), 3)
        self.assertEqual(refs["W24-017"], [f"{FOCUS.name}:2", f"{FOCUS.name}:3"])

    def test_missing_repeated_or_shifted_record(self):
        for rows in (
            self.rows[1:],
            self.rows + self.rows[:1],
            [dict(self.rows[0], test="rail.mjs:2"), *self.rows[1:]],
        ):
            with self.assertRaises(ValueError):
                focus_index(rows, self.source)

    def test_empty_before_or_failed_after(self):
        for field, replacement in (
            ("before", {"firefox": False}),
            ("before", dict.fromkeys(ENGINES, 1)),
            ("panels", dict.fromkeys(ENGINES[:-1], True)),
            ("after", dict.fromkeys(ENGINES, False)),
        ):
            rows = deepcopy(self.rows)
            rows[0][field] = replacement
            with self.assertRaisesRegex(ValueError, "lost focus"):
                focus_index(rows, self.source)
