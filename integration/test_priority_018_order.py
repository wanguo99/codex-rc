"""Regression checks for 018 attribution diagnostics, independent of legacy verdicts."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from batch import FE, ROOT, git, read_pins
import priority_018_order as order
import priority_018_results as results


class OrderTests(unittest.TestCase):
    def test_early_rejection_keeps_original_error_and_report(self):
        # A synthetic rejected promise crosses one event-loop turn while login is still pending.
        fragment = """const initial = page.waitForResponse(api + 'targets')
        await new Promise(resolve=>setImmediate(resolve))
        return (await (await initial).json())"""
        guarded = order.guard(fragment, "initial", "(await (await initial).json())")
        for source, expected in ((fragment, False), (guarded, True)):
            script = (
                """const api='fixture/'
            const failure = new Error('fixture')
            const page={waitForResponse: () => Promise.reject(failure)}
            async function run() {"""
                + source
                + """}
            run().then(() => {process.exitCode=2}, err => {
              if (err===failure) console.log("original-error")
              else process.exitCode=3
            })"""
            )
            completed = subprocess.run(
                ["node", "--unhandled-rejections=strict", "-e", script], capture_output=True, timeout=10
            )
            self.assertEqual(completed.returncode == 0, expected)
            self.assertEqual(completed.stdout == b"original-error\n", expected)

    def test_reconnect_requires_read_after_same_subscription(self):
        tags = list(order.main.expected()["clients"])
        self.assertFalse(order.check_ids("clients", tags))
        i = tags.index("FE7-reconnect")
        for marker in ("0", "1"):
            tags2 = tags[:i] + ["INT018.reconnect." + marker] + tags[i:]
            self.assertTrue(order.check_ids("clients", tags2))
            self.assertFalse(order.check_ids("clients", tags2[:-1]))
        self.assertFalse(order.check_ids("clients", tags[:i] + ["INT018.reconnect.2"] + tags[i:]))

    def test_stale_plan_or_wrong_request_cannot_be_counted(self):
        tags = list(order.main.expected()["report"])
        i = tags.index("W19-357.invalid")

        def check(mode, tag):
            return order.check_ids(mode, tags[:i] + ["INT018.invalid." + tag] + tags[i:])

        self.assertTrue(check("report-bound", "111111"))
        self.assertFalse(check("report-extra", "111111"))
        for i2 in range(6):
            self.assertFalse(check("report-bound", "1" * i2 + "0" + "1" * (5 - i2)))

    def test_constrained_wait_keeps_original_timeout_scope_and_native_checks(self):
        pin = read_pins(order.main.PINS)[FE]
        with TemporaryDirectory() as temp:
            src = Path(temp)
            fixtures = src / "scripts/frontend_acceptance"
            fixtures.mkdir(parents=True)
            for name in (*order.controls.SCRIPTS, "interaction_pair.mjs"):
                (fixtures / name).write_bytes(git(ROOT, "show", pin + ":scripts/frontend_acceptance/" + name))
            initial = (fixtures / "fe11_report_pair.mjs").read_text()
            order.prepare(src, ["clients", "detail-joined", "report-bound"], "C")
            joined = (fixtures / "interaction_coalesced_pair.mjs").read_text()
            for marker in (
                "await available.promise",
                "state.held++",
                "state.returned++",
                "await p.dot.waitFor",
                "clean(a, b, 2)",
            ):
                self.assertIn(marker, joined)
            reader = (fixtures / "plan_fixture.mjs").read_text()
            for marker in (
                "timeout: 18000",
                "data.epoch === epoch",
                "data.targetId === t.id",
                "data.thread.id === raw",
                "after(response.request())",
                "throw result.error",
            ):
                self.assertIn(marker, reader)
            pilot = (fixtures / "interaction_pair.mjs").read_text()
            for marker in (
                "performance.now() + 14000",
                "subscribed.get(reply.request()) === next",
                "fresh.epoch === a.epoch",
                "one(fresh.pending).contextVersion === a.first.contextVersion",
            ):
                self.assertIn(marker, pilot)
            bound = (fixtures / "fe11_report_pair.mjs").read_text()
            self.assertEqual(
                order.report(initial, "report-extra"), bound.replace("bound: true", "bound: false")
            )
            for marker in (
                "gate.index = requests.length",
                "count() === 5",
                "invalid.thread.planReportId !== repeat.thread.planReportId",
                "W19-350.replacement",
                "performance.now() - start >= 60000",
            ):
                self.assertIn(marker, bound)

    def test_export_requires_diagnostic_hook(self):
        rows = [dict(group="C", case=c, engine="chromium", view="touch") for c in ("clients", "report-bound")]
        driver = Path(order.__file__)
        proof = {driver.name: order.digest(driver)}
        results.validate_inputs("C", "order", rows, proof)
        with self.assertRaises(ValueError):
            results.validate_inputs("C", "order", rows, {})
        with self.assertRaises(ValueError):
            results.validate_inputs("C", "repeat", rows, proof)


if __name__ == "__main__":
    unittest.main()
