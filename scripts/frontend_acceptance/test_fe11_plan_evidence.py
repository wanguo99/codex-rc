"""Reject incomplete, contradictory and foreign evidence without starting any service."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fe11_plan_evidence import ACCOUNT, BASE, NATIVE, bindings, python_log, records, rules, validate

REQUEST = [
    "W19-772.proposal",
    "W19-773.revision",
    "W19-349.report",
    "W19-778.repeat",
    "W19-350.cancel",
    "W19-357.invalid",
    "W19-350.replacement",
]


def report(ids, source="fe11_report_pair.mjs"):
    events = []
    for key in ids:
        file = (
            "registry_fixture.mjs"
            if key == ACCOUNT
            else "fe11_task_views_pair.py"
            if key == NATIVE
            else source
        )
        events.append(
            dict(
                id=key,
                check=f"{BASE / file}:1",
                column="serviceChecks" if key == NATIVE else "checks",
                viewport=dict(width=390, height=844),
                input="touch",
            )
        )
    row = dict(status="observed", elapsed=70.0, checks=events)
    gaps = sorted(item for item in ids if item.endswith(".gap"))
    result = dict(status="observed", version="1", gaps=gaps, negative=gaps)
    for column in ("checks", "serviceChecks"):
        result[column] = [[e["id"], e["check"]] for e in events if e["column"] == column]
    return result, row


class PlanEvidence(unittest.TestCase):
    def test_complete_receipts_and_variants(self):
        ok = report([*REQUEST, ACCOUNT])
        self.assertEqual(validate("report", "B", "narrow", *ok)["status"], "observed")
        with self.assertRaises(ValueError):
            validate("report-timeout", "B", "narrow", *ok)
        with self.assertRaises(ValueError):
            validate("report", "B", "default", *ok)
        with self.assertRaises(ValueError):
            validate("report", "D", "narrow", *ok)
        for key in [*REQUEST, ACCOUNT]:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                validate("report", "B", "narrow", *report([i for i in [*REQUEST, ACCOUNT] if i != key]))
        for replacement in (
            [*REQUEST, ACCOUNT, ACCOUNT],
            [*REQUEST[::-1], ACCOUNT],
            [*REQUEST[:3], "W19-356.earlyEnd.gap", ACCOUNT],
        ):
            with self.assertRaises(ValueError):
                validate("report", "B", "narrow", *report(replacement))
        with self.assertRaises(ValueError):
            validate("report", "B", "narrow", *report([*REQUEST, ACCOUNT], "plan_clarification_pair.mjs"))

    def test_timeout_preserves_rust_gap(self):
        finding, row = report([*REQUEST[:2], "FE11.rust.report.gap", "W19-358.timeout", ACCOUNT])
        observed = validate("report-timeout", "C", "narrow", finding, row)
        self.assertEqual(observed["status"], "gap")
        items = list(records("C", {"report-timeout-narrow-chromium": observed}))
        self.assertEqual(len(items), 36)
        self.assertEqual(sum(item.get("timeoutObserved", False) for item in items), 1)
        self.assertIn("gap", next(row for row in items if row.get("timeoutObserved"))["paths"][0].values())
        for elapsed in (59.999, float("inf"), False):
            with self.assertRaises(ValueError):
                validate("report-timeout", "C", "narrow", finding, {**row, "elapsed": elapsed})
        with self.assertRaises(ValueError):
            validate("report-timeout", "C", "narrow", {**finding, "negative": []}, row)

    def test_alternate_scenarios_are_not_the_strict_result(self):
        early = report([*REQUEST[:3], "W19-356.earlyEnd.gap", ACCOUNT])
        gap = validate("report-early-end", "A", "narrow", *early)
        with self.assertRaises(ValueError):
            validate("report-early-end", "B", "narrow", *early)
        rc = list(records("A", {"report-early-end-narrow-firefox": gap}))
        target = next(
            r for r in rc if r["id"] == "W19-356" and r["engine"] == "firefox" and r["width"] == "narrow"
        )
        self.assertEqual(target["paths"], [{"report-narrow-firefox": "missing"}])
        self.assertEqual(target["counterexample"], {"report-early-end-narrow-firefox": "gap"})
        with self.assertRaises(ValueError):
            validate("report", "B", "narrow", {"status": "failed"}, {"status": "failed", "checks": [1]})

    def test_native_and_scope_checks_are_mandatory(self):
        names = ["FE8.early.before", "W19-777.start", "W19-358.start", "W19-777.review", ACCOUNT, NATIVE]
        start = report(names, "plan_clarification_pair.mjs")
        self.assertEqual(validate("task_views-start", "D", "narrow", *start)["status"], "observed")
        with self.assertRaises(ValueError):
            validate("task_views-steer", "D", "narrow", *start)
        with self.assertRaises(ValueError):
            validate("task_views-start", "D", "narrow", *report(names[:-1], "plan_clarification_pair.mjs"))
        names = [
            "FE11.retention.confirmed",
            ACCOUNT,
            "FE11.retention.scope.reconnect",
            "W19-115.reconnect",
            ACCOUNT,
            "FE11.retention.scope.restart",
            "W19-115.restart",
            ACCOUNT,
        ]
        validate("retention", "B", "narrow", *report(names, "fe11_retention_pair.mjs"))
        for index in range(len(names)):
            with self.assertRaises(ValueError):
                validate(
                    "retention",
                    "B",
                    "narrow",
                    *report(names[:index] + names[index + 1 :], "fe11_retention_pair.mjs"),
                )
        self.assertEqual(
            set(rules()["requirements"]), {"F18-016", "W19-108", "W19-351", "W19-356", "W19-358", "W19-778"}
        )

    def test_asgi_rejects_failures_and_incomplete_logs(self):
        line = "test_exact_capacity (__main__.Capacity.test_exact_capacity) ... ok"
        summary = "\n\n------\nRan 1 test in 1.2s\n\nOK\n"
        with TemporaryDirectory() as root:
            log = Path(root) / "results"
            log.write_text(line + summary)
            self.assertEqual(list(python_log(log, "capacity")["tests"]), ["test_exact_capacity"])
            for text in (
                line,
                line + "\n" + line + summary,
                line.replace("ok", "FAIL") + summary,
                line.replace("exact", "wrong") + summary,
                line + summary.replace("1 test", "2 tests"),
            ):
                log.write_text(text)
                with self.assertRaises(ValueError):
                    python_log(log, "capacity")

    def test_build_identity_is_not_interchangeable(self):
        asset = dict(
            group="D",
            publicFiles=2,
            compressedFiles={},
            compressedSha256="a",
            manifestSha256="b",
            rustSha256="c",
        )
        with (
            patch("fe11_plan_evidence.sources", return_value={}),
            patch("fe11_plan_evidence.complete_lines", return_value=[]),
        ):
            for key in ("manifestSha256", "rustSha256", "compressedSha256"):
                with patch(
                    "fe11_plan_evidence.review", side_effect=[(asset, {}), ({**asset, key: "changed"}, {})]
                ):
                    with self.assertRaises(ValueError):
                        bindings("D", dict(standard=Path.cwd(), supplement=Path.cwd()), None, False, None)


if __name__ == "__main__":
    unittest.main()
