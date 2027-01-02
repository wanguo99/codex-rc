"""Protect the existing measurement thresholds and failure separation."""

import json
from pathlib import Path
import unittest
from copy import deepcopy

from load_results import catalog, fields, percentile, retry_jobs, startup, timeline, viewport
from quality_results import limits


class Load(unittest.TestCase):
    def test_published_web_assets_and_failures_match_both_batches(self):
        for number in ("001", "007"):
            directory = Path(__file__).resolve().parents[1] / "docs/acceptance" / number
            matrix = json.loads((directory / "matrix.json").read_bytes())
            data = json.loads((directory / "load.json").read_bytes())
            self.assertEqual(data["batch"], matrix["batch"])
            self.assertEqual(data["harness"], matrix["branches"]["feature/rust-rc-frontend"]["commit"])
            self.assertEqual(data["web"], {g: matrix["groups"][g]["frontendSha256"] for g in "AB"})
            self.assertEqual(len(data["first"]), 43)
            self.assertEqual(sum(row["result"]["samples"] for row in data["startup"].values()), 90)
            self.assertEqual(
                set(data["retest"]), {"-".join(k) for k in retry_jobs(data["batch"], data["first"])}
            )
            for key, row in data["retest"].items():
                self.assertEqual(row["fixture"], data["first"][key]["fixture"])
                self.assertEqual(row["exit"], 1)
                self.assertEqual(row["result"], data["first"][key]["result"])

    def test_new_batch_repeats_every_failed_viewport_and_only_those(self):
        current = "0758f07e88b04e8ab9c79280b0d73ac0"
        original = "82df2e9cf94b42e9a5402b0995879a91"
        old = {("A", job, "chromium") for job in ("rail", "accessible")}
        failed = old | {("A", "rail", "firefox"), ("B", "rail", "webkit")}
        first = {"-".join(k): {"exit": 1} for k in failed}
        first["A-panel-firefox"] = {"exit": 0}
        self.assertEqual(retry_jobs(original, first), old)
        self.assertEqual(retry_jobs(current, first), failed)
        from candidate_series import CANDIDATES

        for batch, _ in CANDIDATES.values():
            self.assertEqual(retry_jobs(batch, first), failed)
            with self.assertRaises(ValueError):
                retry_jobs(batch, {"A-catalog-chromium": {"exit": 1}})
        with self.assertRaises(ValueError):
            retry_jobs("379405bc89bb4cb18ccf9836a9aca5b5", first)
        with self.assertRaises(ValueError):
            retry_jobs(original, {})
        self.assertFalse(retry_jobs(current, {"A-rail-firefox": {"exit": 0}}))
        with self.assertRaises(ValueError):
            retry_jobs(current, {"A-timeline-webkit": {"exit": 1}})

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
        webkit = deepcopy(rows)
        for i in (0, 3):
            webkit[i]["switching"].update(switches=20, subscribed=20)
        for row in webkit:
            row["engine"] = "webkit"
        webkit[1]["reading"] = reading | dict(followed=False)
        with self.assertRaises(ValueError):
            timeline(webkit, "webkit")
        observed = timeline(webkit, "webkit", missed_desktop=True)
        self.assertFalse(observed["desktop"]["reading"]["followed"])
        from candidate_series import CANDIDATES

        first = {"A-timeline-webkit": dict(exit=1, result=observed)}
        self.assertEqual(retry_jobs(CANDIDATES["010"][0], first), {("A", "timeline", "webkit")})
        with self.assertRaises(ValueError):
            retry_jobs(CANDIDATES["010"][0], {"B-timeline-webkit": first["A-timeline-webkit"]})
        for change in (dict(followed=True), dict(gaps=1), dict(duplicates=1), dict(drift=4)):
            invalid = deepcopy(webkit)
            invalid[1]["reading"].update(change)
            with self.assertRaises(ValueError):
                timeline(invalid, "webkit", missed_desktop=True)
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
