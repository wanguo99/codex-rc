"""Validate the candidate protocol inputs and reject incomplete or substituted probes."""

from collections import Counter
from copy import deepcopy
from types import SimpleNamespace
import unittest

from candidate_review_inputs import Inputs
import candidate_protocol_probes as probes
import candidate_protocols as report
from candidate_upload_coverage import classify
from channel_results import CASES
import protocol_review


def initial():
    failed = dict(exit=1, script="a" * 64)
    ok = dict(
        exit=0,
        script="a" * 64,
        capture="b" * 64,
        log="c" * 64,
        samples=1,
        cases=sorted(CASES["terminal_browser"].split()),
    )
    return dict(
        extra={
            "firefox": dict(terminal_browser=failed, workspace_presence={}),
            "webkit": dict(terminal_browser=ok, workspace_presence={}),
            "firefox-synthetic-paste": dict(terminal_browser=ok | dict(script="d" * 64)),
        },
        extraRepeats={"firefox": dict(terminal_browser=ok)},
    )


class BrowserInputs(unittest.TestCase):
    def test_interruption_is_not_a_failed_case_on_the_other_side(self):
        item = dict(
            exit=1, log="b" * 64, lastStarted=["Python", "mobile"], beforeFailure={"Python": [], "Rust": []}
        )
        record = dict(original={"terminal_browser": item}, extra={})
        rows = report.channel_cases({"D": record})
        self.assertEqual(len(rows), 10)
        entered = [r for r in rows if r[7] == "开始后中止"]
        self.assertEqual(len(entered), 1)
        self.assertEqual(entered[0][1:5], ["B", "Python", "terminal_browser", "mobile"])
        self.assertEqual(entered[0][-2], [])
        self.assertTrue(all(r[7] == "无完成记录" for r in rows if r[1] == "D"))
        item["beforeFailure"]["Python"].append("mobile")
        with self.assertRaises(ValueError):
            report.channel_cases({"D": record})

    def test_timeout_or_status_alone_cannot_prove_destination(self):
        key = "B-firefox-touch-late"
        partial = dict(exit=1, result="unobserved", reason="timeout", checks=[], host=dict(changedExact=1))
        moved, fields = classify(key, partial)
        self.assertFalse(moved)
        self.assertEqual(fields[7:17], [""] * 10)
        row = dict(
            exit=0,
            checks=["done"],
            result="changed-directory",
            host=dict(
                group="B",
                case="late",
                verified=True,
                changedExact=1,
                originalExact=0,
                starts=0,
                steers=0,
                answers=0,
                threadStarts=0,
                interrupts=0,
                resumes=1,
            ),
            page=dict(group="B", case="late", attempts=1, statuses=[201]),
        )
        moved, after = classify(key, row)
        self.assertTrue(moved)
        self.assertEqual(len(after), len(fields))
        row["host"]["changedExact"] = 0
        with self.assertRaises(ValueError):
            classify(key, row)

    def test_synthetic_paste_cannot_fill_in_for_literal_repeat(self):
        first = initial()
        first["extraRepeats"] = {}
        with self.assertRaises(ValueError):
            report.include_repeats(first)
        first = initial()
        first["extraRepeats"]["firefox"] = first["extra"]["firefox-synthetic-paste"]
        with self.assertRaises(ValueError):
            report.include_repeats(first)

    def test_no_original_error_or_missing_case_disallows_retry(self):
        first = initial()
        first["extra"]["firefox"]["terminal_browser"]["exit"] = 0
        with self.assertRaises(ValueError):
            report.include_repeats(first)
        first = initial()
        first["extraRepeats"]["firefox"]["terminal_browser"]["cases"].pop()
        with self.assertRaises(ValueError):
            report.include_repeats(first)

    def test_exit_preserved_and_retest_added(self):
        first = initial()
        result = report.include_repeats(first)
        self.assertNotIn("firefox-repeat", first["extra"])
        self.assertEqual(result["extra"]["firefox"]["terminal_browser"]["exit"], 1)
        self.assertEqual(result["extra"]["firefox-repeat"]["terminal_browser"]["exit"], 0)
        self.assertIn("firefox-synthetic-paste", result["extra"])

    def test_empty_or_duplicate_browser_suite(self):
        with self.assertRaises(ValueError):
            report.full_suite(SimpleNamespace(lines=lambda name: []), "cycles")
        row = {"case": "clients", "engine": "chromium", "group": "D", "view": "touch"}
        with self.assertRaises(ValueError):
            report.full_suite(SimpleNamespace(lines=lambda name: [row | {"case": "unapproved"}]), "cycles")


class Frozen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = Inputs(True)

    def test_confirm_all_h_and_ws_definitions(self):
        driver = report.review(self.data)
        endpoints, frames = driver.definitions(self.data)
        self.assertEqual(len(endpoints), 114)
        self.assertEqual(len(frames), 66)
        self.assertTrue(report.EXTRA.keys() <= {r["操作"] for r in endpoints})
        self.assertIsNot(driver.HTTP_NOTES, protocol_review.HTTP_NOTES)
        h = {r[0]: r for r in self.data.extra_tables["http-contracts"][1]}
        self.assertEqual(len(h), 114)
        self.assertEqual(h["H101"][9], ["application/octet-stream binary"])
        self.assertIn("header.Content-Length*", h["H101"][7])
        self.assertTrue(h["H101"][10][0].startswith("201 "))
        self.assertEqual(h["H001"][6], "platform-admin")
        ws = self.data.extra_tables["websocket-contracts"][1]
        self.assertEqual(len(ws), 66)
        self.assertEqual((ws[22][1], ws[64][1]), ("E05", "T07"))

    def test_native_repeats_and_instrumented_close_have_separate_outcomes(self):
        local = Inputs()
        channels = report.channels(local)
        self.assertEqual(set(channels), set("CD"))
        rows = local.extra_tables["channel-cases"][1]
        self.assertEqual(Counter(r[0] for r in rows), {"C": 202, "D": 202})
        self.assertEqual(Counter(r[7] for r in rows), {"已完成": 360, "开始后中止": 8, "无完成记录": 36})
        self.assertEqual(sum(r[5] == "initial" and r[7] == "已完成" for r in rows), 232)
        for pair, entry in channels.items():
            attempts = entry["extra"]
            for key in ("firefox", "firefox-repeat"):
                item = attempts[key]["terminal_browser"]
                self.assertEqual(item["lastStarted"], ["Python", "mobile"])
                self.assertEqual(item["beforeFailure"], {"Python": [], "Rust": []})
            self.assertEqual(attempts["firefox-synthetic-paste"]["terminal_browser"]["exit"], 0)
            for key in ("webkit", "webkit-repeat"):
                self.assertEqual(attempts[key]["terminal_browser"]["lastStarted"], ["Rust", "replacement"])
            for key in ("webkit-close-1", "webkit-close-2"):
                sides = attempts[key]["terminal_browser"]["closeStatus"]
                self.assertEqual(sides["Rust"], dict(closed=True, clean=False, errors=1))
                self.assertEqual(sides["Python"], dict(closed=True, clean=True, errors=0))
            for number in (47, 66):
                marker = report.protocols.NOTES[number - 1].split("|")[0]
                for group, expected in ((pair, "未通过"), (entry["reference"], "部分验证")):
                    self.assertEqual(
                        protocol_review.ws_state(number, marker, group, channels, [], {}), expected
                    )

    def test_simulations_not_labeled_service(self):
        result = probes.simulations(self.data)
        self.assertEqual(set(result), {7, 23, 46, 51, 52, 53, 56, 62, 63, 65})
        for n, (groups, _, _) in result.items():
            for g in "ABCD":
                state = protocol_review.ws_state(n, "-", g, {}, [], result)
                self.assertEqual(state, "仅模拟" if g in groups else "未测试")

    def test_service_coverage_keeps_failed_probes_and_mixed_samples_separate(self):
        records = self.data.services
        self.assertEqual(set(records), set("CD"))
        for group, first, missing in (("C", 3, set()), ("D", 7, {"chat_controls", "late"})):
            data = records[group]
            calls = data["attempts"]
            self.assertEqual(len(calls), 234)
            self.assertEqual(sum(bool(r[0]["exit"]) for r in calls.values()), first)
            self.assertEqual({s for s, r in calls.items() if r[-1]["exit"]}, missing)
            self.assertTrue(all("samples" not in calls[n][-1] for n in missing))
            self.assertEqual(sum(r[-1].get("samples") == 0 for r in calls.values()), 32)
            self.assertEqual(
                {s for s, r in calls.items() if r[-1]["mode"] == "adapted"},
                {"package_info", "platform_package"},
            )
        rows, _ = protocol_review.definitions(self.data)
        local = Inputs(True)
        local.misplaced = report.uploads.destination(local)
        _, statuses = report.pages(local)
        outcomes, samples = protocol_review.http_rows(rows, records, statuses)
        self.assertEqual(Counter(s[2] for s in samples), {"python": 5288, "rust": 5424, "mixed": 132})
        self.assertEqual(Counter(s[3] for s in samples), {"checked": 7408, "rejected": 3224, "error": 212})
        for group, offset in zip("ABCD", range(6, 22, 4), strict=True):
            expected = {"H065", "H097", "H101"}
            if group in "CD":
                expected.update({"H020", "H060", "H109"})
            self.assertEqual({r[0] for r in outcomes if r[offset] == "未通过"}, expected)
            self.assertTrue(all(r[offset + 1] for r in outcomes))

    def test_restore_counts_and_short_plan(self):
        probes.maintenance(self.data)
        probes.plan(self.data)
        wrong = deepcopy(self.data.read("restore-triggers"))
        row = next(row for row in wrong["results"] if row["case"] == "imported")
        row["stages"]["restartE00"]["attempts"] = 1
        with self.assertRaises(ValueError):
            probes.restore(wrong)

    def test_upload_diagnostics_do_not_replace_unfinished_runs(self):
        groups = report.uploads.destination(self.data)
        self.assertEqual(groups, set("ABCD"))
        partial = self.data.extra_tables["upload-partial"][1]
        self.assertEqual([r[5] for r in partial], [0, 0, 1])
        self.assertEqual([r[4] for r in partial], [255, 255, 290])
        all_rows = self.data.extra_tables["upload-destination"][1]
        self.assertEqual(len(all_rows), 102)
        self.assertEqual(sum(r[-1] == "未判" for r in all_rows), 3)
        diagnostics = self.data.extra_tables["upload-diagnostics"][1]
        self.assertEqual(sum(r[7] == "夹具异常" for r in diagnostics), 3)
        self.assertEqual(sum(r[7] == "changed-directory" for r in diagnostics), 4)
        self.assertEqual(sum(r[7] == "blocked-offer" for r in diagnostics), 4)

    def test_completion_and_answers_retain_service_scope(self):
        probes.completion(self.data)
        probes.answer(self.data)
        completion = self.data.extra_tables["completion"][1]
        self.assertEqual(len(completion), 24)
        for row in completion:
            expected = [2, 1, 1, "", "", 0] if row[2] in "AB" else ["", "", "", 2, 1, 0]
            self.assertEqual(row[-6:], expected)
        records = self.data.extra_tables["regeneration"][1]
        self.assertEqual(len(records), 6)
        self.assertEqual(sum(r[2] == 0 and r[3] == "未通过" for r in records), 4)
        answers = self.data.extra_tables["answer-uncertain"][1]
        self.assertEqual(len(answers), 6)
        self.assertTrue(all(row[-1][-1] == "verified=2" for row in answers))

    def test_original_delivery_before_and_after_and_unfinished_upload(self):
        probes.delivery(self.data)
        delivery = self.data.extra_tables["delivery-switch"][1]
        self.assertEqual(len(delivery), 36)
        for _, case, _, _, code, actions, original, other, _ in delivery:
            operation, when = case.split("-")
            expected = [] if operation == "start" else ["turn/start"]
            if when == "after":
                expected.append(f"turn/{operation}")
            self.assertEqual((code, actions, original, other), (0, expected, len(expected), 0))
        self.assertTrue(report.uploads.in_flight(self.data))
        records = self.data.extra_tables["upload-switch"][1]
        self.assertEqual(len(records), 7)
        stopped = [r for r in records if r[3] != 0]
        self.assertEqual([r[0] for r in stopped], ["首轮", "复测"])
        for row in stopped:
            self.assertEqual(row[1:5], ["webkit", "touch", 1, "FE3.account.scope"])
            self.assertEqual(row[5][-1], "INT.uploadSwitch.noReplay")
            self.assertTrue(all(value == "" for value in row[6:]))

    def test_specific_page_retries_keep_original_line_and_batch(self):
        data = self.data
        names = {key: report.full_suite(data, key) for key in ("lifecycle", "priority", "cycles")}
        report.trace_rows(data, names)
        table = data.extra_tables["browser"][1]
        self.assertEqual(len(table), 156)
        again = [r for r in table if r[0].startswith("retests/")]
        self.assertEqual(len(again), 44)
        self.assertEqual(sum(r[3] == "H060" for r in again), 12)
        self.assertEqual(sum(r[3] == "H109" for r in again), 32)
        self.assertEqual({r[4] for r in again}, set("CD"))
        for r in again:
            first = names[r[0].split("/")[1].split(".")[0]][r[2] - 1]
            self.assertEqual([first[key] for key in ("group", "case", "engine", "view")], r[4:8])
            self.assertEqual(first["failure"], r[9])
        self.assertEqual(sum(r[3] == "WSS" for r in table), 24)
        for copied in (names["cycles"][:-1], names["cycles"] + names["cycles"][:1]):
            with self.assertRaises(ValueError):
                data.retests("cycles", copied)

    def test_order_observation_does_not_assign_a_request_to_primary_timeouts(self):
        report.ranks(self.data)
        rows = self.data.extra_tables["rank-confirm"][1]
        self.assertEqual(
            [r[3] for r in rows],
            ["held-timeout", "no-report", "complete", "complete", "socket-path", "complete"],
        )
        self.assertEqual([r[7] for r in rows], ["", "", "", "", "", 1])
        self.assertEqual(rows[-1][8:12], [200, 1, ["3", "2"], ["0", "0"]])

    def test_transition_uses_recorded_driver_and_matching_engines(self):
        from transition_sources import original_baseline

        current = report.candidate_transition_links.review.ENGINES
        self.assertEqual(
            original_baseline(current),
            "b4aa2a1b99bed7721ceea9f98880293221191ea59cbcb2e9ba153bd2d52406ea",
        )
        with self.assertRaises(ValueError):
            original_baseline(dict(current, chromium="other"))

    def test_transition_service_gate_and_webkit_relay_stay_separate(self):
        report.candidate_transition_links.attach(self.data)
        first = self.data.extra_tables["transitions"][1]
        self.assertEqual(len(first), 158)
        self.assertEqual(sum(r[0].startswith("delivery-switch-") and r[5] == 0 for r in first), 108)
        self.assertEqual(sum(r[0].startswith("answer-uncertain-") and r[5] == 0 for r in first), 18)
        gate = [r for r in first if r[0].startswith("upload-switch-")]
        self.assertEqual(len(gate), 32)
        self.assertEqual(sum(r[5] == 1 and r[6] == "INT.uploadSwitch.held" for r in gate), 16)
        transport = self.data.extra_tables["upload-transport"][1]
        self.assertEqual(len(transport), 17)
        self.assertEqual(sum(r[0] == "observed" and r[7] == 422 for r in transport), 8)
        self.assertEqual(sum(r[0] == "relay" and r[7] == 201 for r in transport), 8)
        self.assertEqual(sum(r[0] == "relay" and r[2] and r[3] == "FE3.account.scope" for r in transport), 2)
        controls = self.data.extra_tables["upload-controls"][1]
        self.assertEqual((len(controls), sum(r[3] for r in controls)), (9, 88))
        callers = self.data.extra_tables["upload-callers"][1]
        self.assertEqual(len(callers), 80)
        self.assertEqual(sum(r[4] for r in callers), 76)


if __name__ == "__main__":
    unittest.main()
