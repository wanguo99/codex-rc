"""Negative controls for per-marker service evidence. No network or browser."""

import unittest

from fe11_delta_move import observed, expected
from pair_evidence import Scenario
from fe11_delta_services import (
    APPROVAL,
    LEGACY,
    NATIVE,
    SCOPE,
    SUMMARY,
    bind,
    expected_extra,
    extra_checks,
    reconcile,
    requirements,
    result,
)

BASE = "scripts/frontend_acceptance/"


def check(ident, path, desktop=False, native=False):
    return dict(
        id=ident,
        check=BASE + path,
        column="serviceChecks" if native else "checks",
        input="mouse" if desktop else "touch",
        viewport=dict(width=1360, height=840) if desktop else dict(width=390, height=844),
    )


def verify(case, checks, width="narrow"):
    finding = dict(
        status="observed",
        negative=[],
        **{
            kind: [[x["id"], x["check"]] for x in checks if x["column"] == kind]
            for kind in ("checks", "serviceChecks")
        },
    )
    extra_checks(case, width, finding, dict(status="observed", checks=checks))


def dual():
    return [
        check("W08-131.desktop", "fe11_selection_pair.mjs:163", True),
        check("W08-132.dual", "fe11_selection_pair.mjs:177"),
        check("W08-133.dual", "fe11_selection_pair.mjs:186"),
        check(SCOPE, "registry_fixture.mjs:75"),
        check("W08-130.reloaded", "fe11_selection_pair.mjs:198", True),
        check(SCOPE, "registry_fixture.mjs:75", True),
    ]


class ServiceEvidence(unittest.TestCase):
    def test_limited_replay_still_requires_every_focus_variant_and_engine(self):
        inputs = [
            (Scenario("interaction_focus_pair", "python", ("--case", kind, *opts)), browser)
            for kind in ("empty", "expand", "move")
            for opts in ((), ("--narrow",))
            for browser in ("chromium", "firefox", "webkit")
        ]
        other = (Scenario("account_pair", "python"), "firefox")
        self.assertEqual(len(expected(inputs + [other], "python", True)), 18)
        self.assertEqual(len(expected(inputs + [other], "python", False)), 19)
        for incomplete in (inputs[1:], inputs[:-1], inputs + [inputs[0]]):
            with self.assertRaises(ValueError):
                expected(incomplete, "python", True)

    def test_second_device_is_touch_only_in_narrow(self):
        calls = dual()
        verify("selection", calls)
        with self.assertRaises(ValueError):
            verify("selection", calls, "default")
        calls[1]["input"] = "mouse"
        with self.assertRaises(ValueError):
            verify("selection", calls)

    def test_desktop_reload_does_not_use_second_viewport(self):
        calls = dual()
        calls[4]["viewport"] = calls[1]["viewport"]
        with self.assertRaises(ValueError):
            verify("selection", calls)

    def test_scope_order_and_count(self):
        calls = dual()
        for bad in (calls[:-1], calls + [calls[-1]], [calls[0], calls[2], calls[1], *calls[3:]]):
            with self.assertRaises(ValueError):
                verify("selection", bad)

    def test_new_expansion_result_cannot_replace_the_focus_move_trial(self):
        calls = [
            check("W18-567", "interaction_focus_pair.mjs:122"),
            check(SCOPE, "registry_fixture.mjs:75"),
        ]
        observed(calls, True)
        with self.assertRaises(ValueError):
            observed(calls, False)
        for change in (dict(id="W18-566"), dict(check=BASE + "interaction_focus_pair.mjs:129")):
            with self.assertRaises(ValueError):
                observed([dict(calls[0], **change), calls[1]], True)

    def test_approval_topic_stack_count(self):
        self.assertEqual(len(expected_extra("interaction-topics", "default")), 33)
        for width in ("default", "narrow"):
            labels = expected_extra("pending-stack", width)
            self.assertEqual((len(labels), labels.count(APPROVAL), labels.count(SUMMARY)), (63, 6, 6))
            self.assertEqual(labels[-1], NATIVE)

    def test_expansion_needs_the_host_result(self):
        calls = [
            check(APPROVAL, "fe11_pending_pair.mjs:13"),
            check(SUMMARY, "fe11_pending_pair.mjs:26"),
            check("W18-566", "interaction_focus_pair.mjs:129"),
            check(SCOPE, "registry_fixture.mjs:75"),
            check(NATIVE, "fe11_pending_pair.py:61", native=True),
        ]
        verify("pending-expand", calls)
        for change in (dict(column="checks"), dict(check=BASE + "fe11_pending_pair.py:62")):
            with self.assertRaises(ValueError):
                verify("pending-expand", [*calls[:-1], dict(calls[-1], **change)])

    def test_gap_is_not_an_observation_for_another_result(self):
        record = dict(
            status="observed", markers={"W19-105.current": ["sync:33"]}, gaps=["FE11.rust.fiveHundred.gap"]
        )
        self.assertEqual(result(["W19-105.current"], record)["status"], "observed")
        self.assertEqual(result(["FE11.plan.fiveHundred"], record)["status"], "gap")
        for label in ("FE11.plan.hundred", "FE11.plan.reportId", "FE11.plan.long", "W19-358.timeout"):
            with self.assertRaises(ValueError):
                result([label], record)

    def test_failed_or_pending_never_supplies_a_positive_marker(self):
        for status in ("not-supplied", "pending", "failed"):
            marker = "W19-778.repeat"
            self.assertEqual(
                result([marker], dict(status=status, markers={marker: ["reply:237"]})), dict(status=status)
            )

    def test_reject_missing_or_duplicate_or_negative_requirement(self):
        for bad in (["plan="], ["plan=x", "plan=y"], ["plan=x,x"], ["plan=FE11.rust.report.gap"], ["x=y"]):
            with self.assertRaises(ValueError):
                requirements(bad)

    def test_width_specific_and_separate_legacy_result(self):
        item = dict(id="W08-132", serviceChecks=["selection=W08-132.dual", LEGACY + "=W18-567"])
        records = reconcile(item, {})["observations"]
        self.assertEqual(len(records), 4)
        self.assertTrue(all("narrow" in k for k in records if k != LEGACY))
        self.assertEqual(records[LEGACY]["status"], "historical-replay-required")

    def test_marker_must_belong_to_the_indexed_source(self):
        ident = "W18-564"
        alias = "asyncs"
        source = BASE + "interaction_async_pair.mjs"
        item = dict(
            id=ident, serviceChecks=["interaction-topics=" + ident], checks={"service": [alias + ":126"]}
        )
        traces = {
            "interaction-topics-default-chromium": dict(
                status="observed", markers={ident: [source + ":126"]}, gaps=[]
            )
        }
        files = {alias: dict(path=source)}
        bind(item, traces, files)
        traces["interaction-topics-default-chromium"]["markers"][ident].append(source + ":127")
        with self.assertRaises(ValueError):
            bind(item, traces, files)


if __name__ == "__main__":
    unittest.main()
