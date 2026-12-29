"""Require all queue cases, as well as browser and native halves of blank-session evidence."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from explain import BLANK_NATIVE, BLANK_PAGE, blank_result, blank_target
from maintenance import EXPECTED, queue_cases


class Validation(unittest.TestCase):
    def test_queue_result_requires_individual_and_joint_success(self):
        log = "".join(f"{name} (__main__.Fixture.{name}) ... ok\n" for name in EXPECTED)
        footer = "Ran 5 tests in 1.1s\n\nOK\n"
        self.assertEqual(len(queue_cases(log + footer, 0)), 5)
        for bad in [
            log + log + footer,
            log.split("\n", 1)[1] + footer,
            log.replace("... ok", "... FAIL", 1) + footer,
            log + footer.replace("OK", "failed"),
        ]:
            with self.assertRaises(ValueError):
                queue_cases(bad, 0)

    def test_partial_browser_and_native_cannot_prove_blank_creation(self):
        report = dict(
            case="immediate",
            checks=[dict(id=k) for k in BLANK_PAGE],
            serviceChecks=[dict(id=k) for k in BLANK_NATIVE],
            events=dict(installed=2, scriptError=0, unhandledRejection=0),
        )
        self.assertTrue(blank_result("blank-immediate", report))
        self.assertFalse(blank_result("blank-rendered", report))
        self.assertFalse(blank_result("blank-rendered", dict(report, case="rendered")))
        self.assertTrue(
            blank_result(
                "blank-rendered",
                dict(report, case="rendered", checks=report["checks"] + [dict(id="F16-011.rendered")]),
            )
        )
        for k in ("checks", "serviceChecks"):
            for i in range(len(report[k])):
                with self.subTest(k=k, i=i):
                    self.assertFalse(
                        blank_result("blank-immediate", {**report, k: report[k][:i] + report[k][i + 1 :]})
                    )
        for delta in ({"installed": 1}, {"scriptError": 1}, {"unhandledRejection": 1}, {"installed": True}):
            self.assertFalse(
                blank_result("blank-immediate", dict(report, events={**report["events"], **delta}))
            )
        with TemporaryDirectory() as folder:
            probe = Path(folder, "scripts/frontend_acceptance/fe13_blank_pair.py")
            probe.parent.mkdir(parents=True)
            probe.write_text("unknown")
            with self.assertRaisesRegex(ValueError, "Review"):
                blank_target(Path(folder))


if __name__ == "__main__":
    unittest.main()
