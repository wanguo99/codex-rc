"""Bind reviewed behavior to specific, same-build service and browser inputs."""

import json
from pathlib import Path
import unittest

from protocols import (
    browser_sources,
    catalog_pages,
    event_checks,
    page_checks,
    paired_difference,
    webkit_replacement,
)


ACCEPTANCE = Path(__file__).resolve().parents[1] / "docs/acceptance/001"


def rows(name, group):
    with (ACCEPTANCE / (name + ".jsonl")).open() as f:
        return [item for item in map(json.loads, f) if item["group"] == group and item["case"] != "clients"]


def arguments(group):
    matrix = json.loads((ACCEPTANCE / "matrix.json").read_text())
    return group, matrix["groups"][group]["run"], matrix["batch"]


class ProtocolEvidence(unittest.TestCase):
    def test_joint_pages_and_sources_must_stay_with_their_own_batch(self):
        location = ACCEPTANCE.with_name("007")
        joint = json.loads((location / "matrix.json").read_text())
        main = json.loads((ACCEPTANCE / "matrix.json").read_text())
        self.assertEqual(catalog_pages(location / "catalog-version.json", joint), {"A", "B"})
        self.assertEqual(
            browser_sources(joint["batch"]), ("lifecycle.jsonl", "priority.jsonl", "cycles.jsonl")
        )
        self.assertEqual(browser_sources(main["batch"]), ("events.jsonl", "cycles.jsonl", "cycles-ui.jsonl"))
        for folder, other in ((location, main), (ACCEPTANCE, joint)):
            with self.assertRaises(ValueError):
                catalog_pages(folder / "catalog-version.json", other)
        with self.assertRaises(ValueError):
            browser_sources("unknown")
        joint["groups"]["A"]["run"] = main["groups"]["A"]["run"]
        with self.assertRaises(ValueError):
            catalog_pages(location / "catalog-version.json", joint)

    def test_optional_legacy_frames_bind_to_the_two_web_builds(self):
        matrix = json.loads((ACCEPTANCE / "matrix.json").read_text())
        path = ACCEPTANCE / "catalog-version.json"
        self.assertEqual(catalog_pages(path, matrix), {"A", "B"})
        matrix["groups"]["B"]["run"] = matrix["groups"]["D"]["run"]
        with self.assertRaises(ValueError):
            catalog_pages(path, matrix)

    def test_loop_detection_needs_the_exact_observation_in_all_six_profiles(self):
        for group in "ABCD":
            args = arguments(group)
            inputs = rows("cycles", group)
            expected = {"H060", "H109"} if group in "CD" else set()
            self.assertEqual(page_checks(inputs, *args), expected)
            i = next(i for i, r in enumerate(inputs) if r["case"] == "creation-paths")
            for invalid in (
                inputs[:i] + inputs[i + 1 :],
                inputs + [inputs[i]],
                rows("cycles", "B" if group == "A" else "A"),
            ):
                with self.assertRaises(ValueError):
                    page_checks(invalid, *args)
            inputs[i]["assets"] = False
            with self.assertRaises(ValueError):
                page_checks(inputs, *args)

    def test_cycle_trace_requires_observed_extra_items(self):
        args = arguments("D")
        for key in ("run", "batch", "checks", "line", "failure", "reason", "passed", "exit"):
            traces = rows("cycles-ui", "D")
            self.assertEqual(page_checks(traces, *args, traced=True), {"H109"})
            if key == "checks":
                traces[0][key] = [v for v in traces[0][key] if not v.startswith("INT.")]
            else:
                traces[0][key] = None
            with self.assertRaises(ValueError):
                page_checks(traces, *args, traced=True)

    def test_events_cannot_be_pooled_or_inferred_from_valid_sessions(self):
        args = arguments("B")
        frames = rows("events", "B")
        self.assertTrue(event_checks(frames, *args))
        for invalid in (frames[:-1], frames + frames[:1], rows("events", "D")):
            with self.assertRaises(ValueError):
                event_checks(invalid, *args)
        frames[1]["checks"] = [v for v in frames[1]["checks"] if not v.startswith("INT.")]
        with self.assertRaises(ValueError):
            event_checks(frames, *args)

    def test_channel_replacement_requires_both_first_failures_and_diagnostics(self):
        for label in ("webkit", "webkit-repeat", "webkit-close-1", "webkit-close-2"):
            channel = json.loads((ACCEPTANCE / "channels-C.json").read_text())
            self.assertTrue(webkit_replacement(channel))
            report = channel["extra"][label]["terminal_browser"]
            if "closeStatus" in report:
                report["closeStatus"]["Rust"]["closed"] = False
            else:
                report["lastStarted"] = ["Python", "replacement"]
            with self.assertRaises(ValueError):
                webkit_replacement(channel)

    def test_any_2xx_or_error_is_insufficient_to_support_a_specific_difference(self):
        for name, kind, status in (
            ("H054", "rejected", "404"),
            ("H061", "rejected", "422"),
            ("H101", "rejected", "403"),
        ):
            sample = json.loads((ACCEPTANCE / "service-C.json").read_text())
            self.assertIn("/" + status, paired_difference(sample, name))
            sample["http"][name]["rust"][kind][status] = ["another_test"]
            with self.assertRaises(ValueError):
                paired_difference(sample, name)


if __name__ == "__main__":
    unittest.main()
