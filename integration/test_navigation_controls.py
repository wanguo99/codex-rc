"""Negative controls and immutable published 012/013 navigation input populations."""

from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import unittest

from batch import ROOT
import blank_012 as original
from frontend_increment import reviewed
import navigation_013 as newer
import navigation_delays as delays
import navigation_reader as reader
import navigation_review as review
import navigation_stream as stream
import navigation_trace as trace
import paired
from scripts.build.common import digest


def report(n, suffix=""):
    return json.loads((ROOT / f"docs/acceptance/{n}/navigation{suffix}.json").read_bytes())


def key(row):
    return row["group"], row["case"], row["engine"], row["view"]


class Conditions(unittest.TestCase):
    def test_fixed_gate(self):
        for case, delay in delays.DELAYS.items():
            cmd = delays.command("B", case, "touch")
            self.assertEqual(cmd[cmd.index("--reload-ms") + 1], str(delay))
            self.assertIn("--narrow", cmd)
            self.assertIn("--cancel-reload", cmd)
            self.assertEqual("--hold-limits-body" in cmd, case == "body-cancel")
            with self.assertRaises(ValueError):
                delays.command("D", case, "desktop")
        for name in newer.CASES[2:]:
            with self.assertRaises(ValueError):
                newer.command("D", name, "touch")
        with self.assertRaises(ValueError):
            newer.select("unknown")

    def test_counters_cannot_be_used_with_different_sources(self):
        with self.assertRaises(ValueError):
            trace.observe(b"", "changed")
        with self.assertRaises(ValueError):
            trace.observe(b"", sha256(b"").hexdigest())
        for module, kind in [(reader, "-reader"), (stream, "-stream")]:
            fixtures, keys = module.design()
            self.assertEqual(keys, report("013", kind)["fixtures"])
            self.assertEqual(keys, {k: sha256(v).hexdigest() for k, v in fixtures.items()})
            self.assertEqual(digest(Path(module.__file__)), report("013", kind)["tool"])

    def test_reject_duplicate_or_sensitive_fields(self):
        with self.assertRaises(ValueError):
            review.read_report(b'{"checks":[]}\n{"checks":[]}')
        for counters in ({"name": "x"}, {"confirmedSend": True}, {"limitsHeaders": -1}):
            data = json.dumps(dict(checks=[], events=counters)).encode()
            with self.assertRaises(ValueError):
                delays.observations(data, 1, "B", "cancel", "firefox", "desktop", 281)
        with self.assertRaises(ValueError):
            stream.observations(b"", "0", "D", "body-cancel", "firefox", "touch", 281)


class Results(unittest.TestCase):
    def verify(self, n, kind, required, failures):
        data = report(n, kind)
        _, book = reviewed(n)
        self.assertEqual(data["batch"], book["batch"])
        first = data["first"]
        again = data["retest"]
        self.assertEqual(len(first), len(required))
        self.assertEqual(set(map(key, first)), required)
        self.assertEqual({key(r) for r in first if not r["passed"]}, set(map(key, again)))
        self.assertEqual(len(again), failures)
        self.assertEqual(len(set(map(key, again))), failures)
        for r in first + again:
            self.assertEqual(r["batch"], book["batch"])
            self.assertEqual(r["run"], book["groups"][r["group"]]["run"])
            if r["passed"]:
                self.assertEqual(r["events"]["confirmedSend"], 1)
                self.assertIn("F16-011.read", r["checks"])
        return data

    def test_published_matrix(self):
        for n, driver, failed, gate_failed in [("012", original, 5, 4), ("013", newer, 10, 8)]:
            required = set(product("B", driver.CASES, paired.ENGINES, review.VIEWS))
            required.update(product("D", driver.CASES[:2], paired.ENGINES, review.VIEWS))
            data = self.verify(n, "", required, failed)
            self.assertEqual(
                [x["counts"]["pass"] for x in data["http"]["runs"]], [41 if n == "012" else 50, 2, 2, 2]
            )
            gated = set(product("B", delays.cases(n), paired.ENGINES, review.VIEWS))
            self.verify(n, "-delays", gated, gate_failed)
            observed = report(n, "-trace")["observations"]
            self.assertEqual(len(observed), len(gated))
            self.assertEqual(set(map(key, observed)), gated)

    def test_interruption_and_pilots_are_distinct(self):
        expected = set(product("B", ("body-cancel",), paired.ENGINES, review.VIEWS))
        pilot = report("013", "-pilot")["excluded"]
        self.assertEqual(set(map(key, pilot)), expected)
        self.assertTrue(
            all(not r["truncated"] and not r["passed"] and not r["timing"]["reloads"] for r in pilot)
        )
        for variant in ("-stream", "-reader"):
            result = self.verify("013", variant, expected, 2)
            for r in result["first"] + result["retest"]:
                self.assertEqual(r["truncated"], 1)
                ev = r["events"]
                self.assertEqual(ev["limitsHeaders"], 200)
                self.assertEqual(ev["limitsInterrupted"], 1)
                self.assertEqual(ev["trace_cancelled"], 1)
                self.assertEqual(r["passed"], r["engine"] != "firefox")
                if variant == "-reader" and r["engine"] == "firefox":
                    self.assertEqual(
                        (ev["diag_abortError"], ev["diag_get"], r["readsAfterNavigation"]), (1, 1, 0)
                    )
