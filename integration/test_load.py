"""Protect the existing measurement thresholds and failure separation."""

import unittest
from copy import deepcopy

from load_results import catalog, fields, percentile, startup, timeline, viewport
from quality_results import limits


class Load(unittest.TestCase):
    def test_published_size_limits_still_apply(self):
        original = dict(workspace=dict(actual=9, max=10))
        tighter = dict(workspace=dict(actual=7, max=8))
        self.assertEqual(limits(original, tighter), ["workspace"])
        for wrong in ({}, dict(workspace=dict(actual=8, max=11)), dict(workspace=dict(actual=10, max=9))):
            with self.assertRaises(ValueError):
                limits(original, wrong)

    def test_missing_business_phase_cannot_count_as_zero(self):
        rows = [
            dict(
                scenario=name,
                engine="webkit",
                sample=i,
                marks=dict(message=123),
                startup=dict(startedTotal=10, startedIdentity=1),
            )
            for name in ("fast", "120ms", "150ms", "150ms-slow-peer", "active-first")
            for i in (1, 2, 3)
        ]
        with self.assertRaisesRegex(ValueError, "Missing phase"):
            startup(rows, "PASS local request budgets (latency is observational)\n", "webkit")

    def test_measurement_boundaries(self):
        self.assertEqual(percentile(list(range(1, 21)), 0.95), 19)
        self.assertEqual(percentile([10, 6, 1], 0.5), 6)
        with self.assertRaises(ValueError):
            percentile([1, float("inf")], 0.5)
        with self.assertRaises(ValueError):
            fields({"checks": "private"}, "checks")
        with self.assertRaises(ValueError):
            catalog([], 3)

    def test_no_unreviewed_focus_or_zoom_failures(self):
        rows = [dict(id=f"W24-{i:03d}", focused=True, engine="chromium") for i in range(25)]
        self.assertFalse(viewport("rail", "chromium", rows, "", 0)["lost"])
        rows[-1]["focused"] = False
        for code in (0, 1):
            with self.assertRaises(ValueError):
                viewport("rail", "chromium", rows, "", code)
        failure = "ERR_ASSERTION at workspace-rail-return.mjs:168:12"
        self.assertEqual(viewport("rail", "chromium", rows, failure, 1)["lost"], ["W24-024"])
        with self.assertRaises(ValueError):
            viewport("accessible", "chromium", [], failure, 1)

    def test_timeline_requires_intact_heaps_and_no_replayed_writes(self):
        switching = dict(
            switches=60,
            subscribed=60,
            sockets=1,
            growth=0,
            reopened=False,
            heap=[1, 2, 1048577],
            dom=[dict(documents=1, nodes=100, jsEventListeners=n) for n in (10, 13, 15)],
        )
        reading = dict(
            drift=3,
            jumped=False,
            followed=True,
            ordered=True,
            getCount=3,
            beforeJump=2,
            bytes=300,
            cursor=True,
            gaps=0,
            duplicates=0,
        )
        sent = dict(
            count=100,
            writes=101,
            pollsSuppressed=1,
            paintP95=100,
            echoP95=200,
            bytes=0,
            missing=0,
            duplicates=0,
            replaced=0,
            blank=0,
            unread=0,
            longTasks=0,
            frames=240,
            gets=dict(transcript=0, catalog=0, control=0, pending=0, operations=200, other=200),
        )
        rows = [
            dict(item, engine="chromium", device=device)
            for device in ("desktop", "mobile")
            for item in (dict(switching=switching), dict(reading=reading), sent)
        ]
        self.assertEqual(timeline(rows, "chromium")["desktop"]["delivery"]["writes"], 101)
        for key, value in (("paintP95", 100.01), ("writes", 102), ("missing", 1)):
            with self.assertRaises(ValueError):
                timeline([*rows[:-1], rows[-1] | {key: value}], "chromium")
        for kind in ("dom", "heap"):
            changed = deepcopy(rows)
            if kind == "dom":
                changed[0]["switching"]["dom"][-1]["jsEventListeners"] += 1
            else:
                changed[0]["switching"]["heap"][-1] += 1
            with self.assertRaises(ValueError):
                timeline(changed, "chromium")
