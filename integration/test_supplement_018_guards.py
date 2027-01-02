"""Negative controls for old/new H045, cancelled H086 and repeated H096 evidence."""

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import supplement_018_guards as probe
import supplement_018_guards_live as live
import supplement_018_guards_prior as prior
import supplement_018_guards_results as results
import supplement_018_guards_steps as steps


class GuardTests(unittest.TestCase):
    def test_roster_requires_order_identity_and_all_seven_checks(self):
        old = dict(request=3, status=200, held=True, manage=True, restricted=False)
        new = dict(request=4, status=200, selected=True, manage=False, restricted=False)
        rows = [[], [], [], [], [old, new], [new, old], [old]]
        body = "".join(
            f"ok {i} - {title}\n# H045 {json.dumps(trace)}\n"
            for i, (title, trace) in enumerate(zip(probe.TITLES, rows, strict=True), 1)
        )
        body += "1..7\n# tests 7\n# pass 7\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
        self.assertEqual(probe.parse("roster", 0, body, "")["responses"]["before"], [old, new])
        for bad in (
            body.replace("ok 2 - ", "ok 3 - "),
            body.replace("before the revocation", "after the revocation"),
            body.replace(json.dumps(new), json.dumps(new | {"request": 2})),
            body.replace(json.dumps([new, old]), json.dumps([old, new])),
            body.replace(json.dumps([old]), json.dumps([new])),
        ):
            with self.assertRaises(ValueError):
                probe.parse("roster", 0, bad, "")

    def test_each_trace_belongs_to_one_terminal_case(self):
        block = "".join("# Subtest: " + title + "\n# H045 []\n" for title in probe.TITLES)
        results.roster_order(block)
        missing = block.replace("# H045 []\n", "", 1)
        for wrong in (missing, missing + "# H045 []\n", "# H045 []\n" + missing):
            with self.assertRaises(ValueError):
                results.roster_order(wrong)

    def test_two_reads_require_both_observations_to_identify_prior_success(self):
        marks = [
            dict(
                stage="control",
                reads=2,
                selected=2,
                aborted=0,
                cancellations=0,
                selectedCancelled=False,
                selectedStatus=200,
                finalStatus=200,
                sameVersion=True,
                posts=1,
            ),
            dict(stage="compare", same=True),
            dict(stage="peer", eof=False, starts=1, confirmed=1, rejected=0, total=1),
            dict(stage="done", eof=False, starts=2, confirmed=2, rejected=1, total=3),
        ]
        text = "".join("INT063:" + json.dumps(mark) + "\n" for mark in marks) + "Ran 1 test in 1.234s\nOK\n"
        with self.assertRaises(ValueError):
            probe.parse("normal", 0, text, "")
        with self.assertRaises(ValueError):
            prior.parse("prior", 0, text, "")
        detailed = 'H086 {"prior":1,"statuses":[200,200]}\n' + text
        self.assertEqual(prior.parse("prior", 0, detailed, "")["observations"], marks)
        for bad in (
            detailed.replace('"prior":1', '"prior":2'),
            detailed.replace("[200,200]", "[null,200]"),
            detailed.replace('"selected": 2', '"selected": 1'),
            detailed.replace('"sameVersion": true', '"sameVersion": false'),
            detailed.replace('"starts": 2', '"starts": 3'),
        ):
            with self.assertRaises(ValueError):
                prior.parse("prior", 0, bad, "")

    def test_network_must_show_two_completed_writes_and_two_fresh_controls(self):
        events = [
            [1, 1, "request", 1, "H086"],
            [2, 1, "failed", 1],
            [3, 1, "request", 2, "H086"],
            [4, 1, "response", 2, 200],
            [5, 1, "request", 3, "H096"],
            [6, 1, "response", 3, 200],
            [7, 1, "request", 4, "H086"],
            [8, 1, "response", 4, 200],
            [9, 1, "request", 5, "H096"],
            [10, 1, "response", 5, 200],
        ]
        row = dict(traffic=results.transport(events), checks=live.CHECKS)
        self.assertEqual(results.verified(row)["turnStart"], 0)
        for i in range(len(events)):
            with self.assertRaises(ValueError):
                results.verified(dict(row, traffic=results.transport(events[:i] + events[i + 1 :])))
        for i in range(len(live.CHECKS)):
            with self.assertRaises(ValueError):
                results.verified(dict(row, checks=live.CHECKS[:i] + live.CHECKS[i + 1 :]))
        wrong = copy.deepcopy(events)
        wrong[-1][1] = 2
        with self.assertRaises(ValueError):
            results.verified(dict(row, traffic=results.transport(wrong)))
        for extra in ([[11, 1, "failed", 5]], [[11, 1, "request", 6, "H096"]]):
            with self.assertRaises(ValueError):
                results.verified(dict(row, traffic=results.transport(events + extra)))

    def test_duplicate_must_match_first_send_and_native_counts(self):
        marks = [
            dict(
                stage="control",
                reads=1,
                selected=1,
                aborted=0,
                cancellations=0,
                selectedCancelled=False,
                selectedStatus=200,
                finalStatus=200,
                sameVersion=True,
                posts=1,
            ),
            dict(stage="compare", same=True),
            dict(stage="peer", eof=False, starts=1, confirmed=1, rejected=0, total=1),
            dict(stage="repeat", eof=False, starts=1, confirmed=1, rejected=1, total=2),
        ]
        text = "".join("INT063:" + json.dumps(m) + "\n" for m in marks)
        self.assertEqual(results.duplicate(text), marks)
        for bad in (
            text.replace('"sameVersion": true', '"sameVersion": false'),
            text.replace('"starts": 1', '"starts": 2'),
            text.replace('"confirmed": 1', '"confirmed": true'),
            text.splitlines()[-1],
        ):
            with self.assertRaises(ValueError):
                results.duplicate(bad)

    def test_steps_valid_only_from_start(self):
        with TemporaryDirectory() as private:
            path = Path(private).resolve() / "steps"
            stages = list(steps.STEPS)
            path.write_text("\n".join(stages[:2]))
            self.assertEqual(steps.read(path), stages[:2])
            path.write_text("\n".join(steps.CONSUMED))
            self.assertEqual(steps.read(path), steps.CONSUMED)
            for bad in ([], stages[1:], stages + stages, stages[:3] + stages[4:]):
                path.write_text("\n".join(bad))
                with self.assertRaises(ValueError):
                    steps.read(path)


if __name__ == "__main__":
    unittest.main()
