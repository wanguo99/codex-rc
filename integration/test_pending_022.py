"""Replay the frozen 019 decision receipts in memory. No candidate execution is credited here."""

from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import pending_022 as lab
import pending_022_results as archive


def tap(row):
    lines = ["TAP version 13"]
    failed = row["tap"].get("failedTests", [])
    for i, title in enumerate(lab.decision.old.SUITES[row["case"]], 1):
        if "observations" in row:
            info = dict(row["observations"][i - 1])
            del info["conforms"]
            lines.extend(["# DETAIL " + json.dumps(info.pop("detail")), "# H091 " + json.dumps(info)])
        lines.extend(["# Subtest: " + title, ("not " if i in failed else "") + f"ok {i} - {title}"])
    lines += [
        "1..2",
        "# tests 2",
        f"# pass {2 - len(failed)}",
        f"# fail {len(failed)}",
        "# skipped 0",
        "# cancelled 0",
        "# todo 0",
    ]
    return "\n".join(lines) + "\n"


class Recheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prior = archive.baseline()

    def test_original_404_and_decision_controls_keep_their_own_verdicts(self):
        for key, (_, reference) in self.prior.items():
            with self.subTest(slot=key):
                parsed = lab.parse(key[1], tap(reference), reference["exit"])
                for k, value in parsed.items():
                    self.assertEqual(value, reference[k])
                self.assertEqual(archive.changed(reference, reference), [])
                self.assertEqual(
                    reference["script"], lab.decision.old.SHA if key[1] == "original" else lab.CONTROL
                )
        with self.assertRaises(ValueError):
            lab.inputs("D")

    def test_missing_reordered_or_repeated_input(self):
        row = self.prior[lab.inputs("B")[0]][1]
        text = tap(row)
        for broken in (
            text.replace("# DETAIL ", "# OMITTED ", 1),
            text.replace("# H091 ", "# DETAIL ", 1),
            text.replace('"status": 503', '"status": 404', 1),
            text.replace('"status": 503', '"status": 404, "status": 503', 1),
            text.replace("1..2", "1..1"),
            text.replace("phone", "desktop"),
        ):
            with self.assertRaises(ValueError):
                lab.parse("503", broken, 0)
        with self.assertRaises(ValueError):
            lab.parse("503", text, False)

    def test_independent_comparison_does_not_turn_a_change_into_a_pass(self):
        before = self.prior[lab.inputs("A")[0]][1]
        after = deepcopy(before)
        after["observations"][1]["pending"].append(200)
        self.assertEqual(archive.changed(after, before), ["phone.pending"])
        self.assertEqual(lab.parse("503", tap(after), 0)["state"], "difference")
        with self.assertRaises(ValueError):
            archive.changed(dict(after, script=lab.decision.old.SHA), before)
        after["observations"][0]["reads"].append([2, 200])
        with self.assertRaises(ValueError):
            archive.changed(after, before)

    def test_candidate_journal_and_tap_are_bound_even_on_failure(self):
        attempt = "a" * 32
        keys = lab.inputs("A")
        meta = dict(groups={"A": {"frontendSha256": "e" * 64}}, serviceStarted=False)
        run = dict(meta, attempt=attempt, inputs=keys, state="failed", phase="complete")
        rows, parsed = [], {}
        for key in keys:
            _, prior = self.prior[key]
            header = dict(zip(archive.FIELDS, key, strict=True), phase="probe", attempt=attempt)
            fields = {k: v for k, v in prior.items() if k not in archive.FIELDS}
            parsed[key[1]] = fields
            rows.extend([dict(header, state="started"), dict(header, **fields)])

        def raw(path):
            if path.name == "run.json":
                return json.dumps(run).encode()
            self.assertEqual(path.name, "attempts.jsonl")
            return "\n".join(map(json.dumps, rows)).encode()

        with (
            patch.object(archive.Path, "read_bytes", raw),
            patch.object(archive, "digest", return_value="a" * 64),
            patch.object(lab, "receipt", side_effect=lambda folder, name, code: parsed[name]),
        ):
            result = archive.collect(lab.ROOT, "A", meta, self.prior)
            self.assertEqual(result["state"], "failed")
            self.assertEqual([r["state"] for r in result["rows"]], ["difference", "difference", "failed"])
            for changed in (dict(serviceStarted=0), dict(groups={"A": {"frontendSha256": "b" * 64}})):
                with self.assertRaises(ValueError):
                    archive.collect(lab.ROOT, "A", meta | changed, self.prior)
            rows[-1]["exit"] = 0
            with self.assertRaises(ValueError):
                archive.collect(lab.ROOT, "A", meta, self.prior)
