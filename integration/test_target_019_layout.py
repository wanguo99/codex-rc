"""Negative controls for the public 019 short-pane observations."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

import target_019_layout_results as audit
from scripts.build.common import digest


class LayoutObservations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = [json.loads(line) for line in audit.OUTPUT.read_bytes().splitlines()]

    def test_first_launches_and_controls(self):
        audit.inspect(self.rows)
        self.assertEqual((digest(Path(audit.probe.__file__)), digest(audit.probe.SCRIPT)), audit.CONTROL)
        self.assertEqual(
            Counter((r["candidate"], r["phase"]) for r in self.rows),
            {
                ("018", "noOverlap"): 15,
                ("018", "usableTrack"): 3,
                ("018", "keyboard"): 1,
                ("018", "complete"): 2,
                ("019", "complete"): 42,
                ("019", "keyboard"): 7,
                ("019", "height90"): 2,
            },
        )

    def test_incomplete_or_duplicate(self):
        for rows in (
            self.rows[1:],
            self.rows[:-1],
            self.rows + self.rows[:1],
            self.rows[:1] * 2 + self.rows[2:],
        ):
            with self.assertRaises(ValueError):
                audit.inspect(rows)

    def test_wrong_identity_or_raw_log(self):
        for key in ("attempt", "run", "frontend", "fixture", "runner", "probe", "web", "log"):
            rows = deepcopy(self.rows)
            rows[1][key] = "0" * len(rows[1][key])
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit.inspect(rows)

    def test_reject_inconsistent_metrics_even_if_raw_log_was_rehashed(self):
        samples = [
            ("pilot", "slider", "h", 0),
            ("pilot", "start", "hit", [False, True, True]),
            ("pilot", "drag", "measured", 1),
            ("pilot", "point", "value", 100),
            ("pilot", "capture", None, 0),
            ("pilot", "loss", None, 2),
            ("pilot", "writes", 0, 1),
            ("pilot", "replies", 1, [True, 200]),
            ("pilot", "postReads", None, 2),
            ("pilot", "private", None, "suppressed"),
            ("timing", "limits", 0, {"pane": 89, "display": True, "shown": [True] * 3}),
            ("boundary", "limits", 1, {"pane": 90, "cssHeight": 90, "display": False, "shown": [False] * 3}),
            ("late", "beforeResponse", None, 20),
            ("late", "afterReply", None, 0),
            ("tab", "tab", "output", False),
            ("immediate", "startEvents", -1, ["click", False, True, True]),
        ]
        for mode, field, part, value in samples:
            label = ("events" if mode == "immediate" else "first") + "-019-" + mode
            meta, suite = audit.series(label)
            engine, key = suite[0]
            row = deepcopy(next(r for r in self.rows if r["series"] == label))
            meta.update(attempt=row["attempt"])
            raw = audit.verify(row, meta, engine, key)
            if part is None:
                row[field] = raw[field] = value
            else:
                row[field][part] = value
            payload = (json.dumps(raw, separators=(",", ":")) + "\n").encode()
            row["log"] = sha256(payload).hexdigest()
            with self.subTest(mode=mode, field=field), self.assertRaises(ValueError):
                audit.verify(row, meta, engine, key)
