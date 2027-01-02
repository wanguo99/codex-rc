"""Verify the diagnostic inputs, replaying only the redacted receipt events."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from batch import ROOT, git
from scripts.build.common import digest
import supplement_018_picker_trace_results as report
import supplement_018_picker_trace as trace

RECEIPT = report.PUBLIC.with_name("picker-trace.jsonl")


def records():
    return [json.loads(line) for line in RECEIPT.read_bytes().splitlines()]


def log(item):
    return "# INT fire " + json.dumps({k: item[k] for k in ("events", "issues", "stages")})


class PickerTraceTests(unittest.TestCase):
    def test_workspace_failure_and_prefix_share_one_attempt(self):
        first = records()[0]
        run = json.loads(RECEIPT.with_name("picker-order.jsonl").read_bytes())
        for field in ("attempt", "batch", "pins", "runner", "groups", "inputs", "serviceStarted"):
            report.exact(run[field], first[field])
        report.exact(run["runner"], digest(Path(report.workspace.__file__)))
        report.exact(run["drivers"], report.workspace.DRIVERS)
        self.assertEqual((run["state"], run["phase"]), ("failed", "complete"))
        (item,) = run["results"]
        self.assertEqual(item["attempt"], first["attempt"])
        report.exact(item["script"], trace.picker.FILES["A"][1])
        report.exact(item["exit"], 1)
        report.exact(
            item["tap"],
            {
                "tests": 429,
                "pass": 425,
                "fail": 1,
                "failedTests": first["failed"],
                "cancelled": 0,
                "skipped": 3,
                "todo": 0,
            },
        )
        report.exact(item["skippedTests"], [286, 287, 295])
        report.exact(item["caseNumber"], first["target"]["number"])
        report.exact(item["targetMs"], first["target"]["targetMs"])
        self.assertIs(item["targetPassed"], False)

    def test_browser_and_relay_counts_are_independent_of_touch(self):
        path = RECEIPT.with_name("picker-channel.jsonl")
        row = json.loads(path.read_bytes())
        script = "tests/workspace/int-fire.mjs"
        source = git(
            ROOT, "show", trace.picker.fixed()["main"] + ":frontend/tests/workspace/interaction-delivery.mjs"
        ).decode()
        observed = report.channel.observe(source)
        report.exact(sha256(observed.encode()).hexdigest(), report.SIGNALS[script])
        self.assertNotIn("page.on('filechooser'", observed)
        report.exact(row["scripts"], report.SIGNALS)
        report.exact(row["runner"], digest(Path(report.channel.__file__)))
        self.assertNotIn(row["attempt"], {r["attempt"] for r in records()})
        self.assertEqual(len(row["results"]), report.channel.REPEATS)

        def check(entries, stages):
            report.signals("# INT signals " + json.dumps(entries), stages)

        for item in row["results"]:
            report.exact(item["exit"], 0)
            report.exact(item["tap"]["pass"], 3)
            report.observation(log(item), "dynamic", False)
            check(item["signals"], item["stages"])
        stages = item["stages"]
        signals = item["signals"]
        for incomplete in (signals[:-1], signals[1:], signals[::-1], signals + signals[:1]):
            with self.assertRaises(ValueError):
                check(incomplete, stages)
        rejected = stages[:-1] + [stages[-1][:4] + [["tapped", 3000], ["rejected", 33000]]]
        check(signals[:-2], rejected)
        check(signals[:-1], rejected)

    def test_original_chooser_wait_and_tap_preserved(self):
        for (driver, _), expected in zip(
            report.SETUP.values(), (report.SCRIPTS, report.CONTROLS, report.PAIRED), strict=True
        ):
            with TemporaryDirectory() as tmp:
                base = Path(tmp)
                for path, value in trace.INPUTS.items():
                    file = base / path
                    file.parent.mkdir(exist_ok=True, parents=True)
                    file.write_bytes(git(ROOT, "show", trace.picker.fixed()["main"] + ":frontend/" + path))
                    self.assertEqual(digest(file), value)
                report.exact(driver.build(base), expected)
                for path in expected:
                    if path.startswith("tests/workspace/"):
                        source = (base / path).read_text().split("test('chat: text files stay", 1)[0]
                        self.assertEqual(source.count("page.waitForEvent('filechooser')"), 1)
                        self.assertIn(
                            "await page.getByRole('button', { name: '添加附件', exact: true }).tap()", source
                        )
                        self.assertIn("await picker\n        ).setFiles([", source)
                        self.assertNotIn("setDefaultTimeout", source)
                        self.assertNotIn("waitForTimeout", source)
                        self.assertIn("await file.waitFor({ state: 'detached', timeout: 3000 })", source)
                        self.assertIn("assert.equal(await input.inputValue(), draft)", source)

    def test_matching_timeout_only(self):
        text = (
            "not ok 97 - "
            + trace.web.TEST
            + "\n  ---\n  duration_ms: 31001.25\n    "
            + report.FIRST
            + "\n  name: 'TimeoutError'\n    at (/workspace/interaction-delivery.mjs:59:29)\n  ...\n"
        )
        result = report.target(text, 97)
        self.assertIs(result["targetPassed"], False)
        self.assertEqual(result["at"], ["interaction-delivery", 59, 29])
        for value in ("30000ms", "filechooser", "TimeoutError", "not ok 97"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                report.target(text.replace(value, "different"), 97)

    def test_distinct_attempts_and_exact_order(self):
        first, *runs = records()
        self.assertEqual(first["scope"], "first-98-only")
        self.assertEqual(first["failed"], [97])
        self.assertEqual(first["target"]["limitMs"], 30000)
        self.assertEqual(first["target"]["at"], ["interaction-delivery", 59, 29])
        self.assertEqual(len({r["attempt"] for r in [first, *runs]}), 1 + len(report.SETUP))
        for run, (driver, repeats) in zip(runs, report.SETUP.values(), strict=True):
            self.assertEqual(run["runner"], digest(Path(driver.__file__)))
            self.assertEqual(run["pins"], trace.picker.fixed())
            self.assertEqual(run["groups"], first["groups"])
            self.assertIs(run["serviceStarted"], False)
            expected = [name + "-" + str(i + 1) for i in range(repeats) for name in driver.CASES]
            for item, name in zip(run["results"], expected, strict=True):
                job = name.split("-")[0]
                self.assertEqual(item["case"], name)
                self.assertEqual(item["attempt"], run["attempt"])
                failed = item["state"] == "failed"
                report.exact(item["exit"], int(failed))
                report.exact(item["target"]["targetPassed"], not failed)
                self.assertEqual(item["tap"]["tests"], len(driver.CASES[job]))
                if job != "neighbors":
                    report.observation(log(item), job, failed)
        failed = runs[0]["results"][1]
        self.assertEqual(failed["tap"]["failedTests"], [2])
        self.assertEqual(failed["stages"][-1][:3], [320, 320, 2])

    def test_reject_reordered_missing_or_reclassified_events(self):
        item = records()[1]["results"][1]
        with self.assertRaises(ValueError):
            report.observation(log(item), "observed", False)
        for bad in (item["events"][:-1], item["events"][::-1], item["events"] * 2):
            with self.assertRaises(ValueError):
                report.observation(log(dict(item, events=bad)), "observed", True)
        item["events"][-2][-3] = 0
        with self.assertRaises(ValueError):
            report.observation(log(item), "observed", True)
