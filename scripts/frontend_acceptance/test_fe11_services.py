"""Current probes require a complete matching browser and service report."""

import unittest
from unittest.mock import patch

from fe11_services import observe, probes
from pair_evidence import ASSETS
from run_pairs import command


class LiveTests(unittest.TestCase):
    def test_paired_inputs_keep_both_strict_reports_and_reproduction(self):
        cases = {group: {p.name: p for p in probes(group)} for group in "ABCD"}
        for group, rows in cases.items():
            self.assertEqual(len(rows), len(list(probes(group))))
            for p in rows.values():
                self.assertEqual(p.backend, "python" if group in ("A", "B") else "rust")
                self.assertEqual("--narrow" in p.args, p.narrow)
                self.assertEqual("--observe-main-gap" in p.args, p.variant == "early-end")
            self.assertIn("report-default", rows)
            self.assertIn("report-timeout-narrow", rows)
        self.assertEqual(
            set(cases["A"]) - set(cases["B"]), {"report-early-end-default", "report-early-end-narrow"}
        )
        for group in "CD":
            self.assertEqual(
                {k: p.args for k, p in cases[group].items()}, {k: p.args for k, p in cases["B"].items()}
            )
        with self.assertRaisesRegex(ValueError, "Rust executable"):
            command(cases["D"]["clients-default"], "firefox", None)

    def test_bad_reports_cannot_keep_partial_credit(self):
        case = next(probes("B"))
        assets = dict.fromkeys(ASSETS, "reference")
        report = dict(
            backend="python",
            engine="firefox",
            browserVersion="1",
            limits=["synthetic"],
            checks=[
                dict(id="W18-712", scope="test", check="scripts/frontend_acceptance/fe11_clients_pair.mjs:1")
            ],
            **assets,
        )
        for change in (
            {"engine": "wrong"},
            {"backend": "rust"},
            {"failed": True},
            {"manifestSha256": "wrong"},
            {},
            {"checks": []},
        ):
            with patch("fe11_services.capture", return_value=[report | change]):
                result = observe(case, "firefox", None, None, assets)
            self.assertEqual(result["status"], "failed")
            self.assertNotIn("checks", result)

    def test_runner_failure_does_not_publish_details(self):
        with patch("fe11_services.capture", side_effect=ValueError("private test output")):
            result = observe(next(probes("A")), "webkit", None, None, {})
        self.assertEqual(result["reason"], "ValueError")
        self.assertNotIn("private", str(result))
