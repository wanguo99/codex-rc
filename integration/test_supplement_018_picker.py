"""No network, browser or service. Replay only fixed source hashes and exported palette samples."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from batch import FE, ROOT, git, read_pins
import catalog_recheck_web as web
from scripts.build.common import digest
import supplement_018_picker as picker
import supplement_018_picker_results as report
import supplement_018_picker_workspace as workspace


def traces():
    return [json.loads(line) for line in report.PUBLIC.with_name("picker.jsonl").read_bytes().splitlines()]


def sample(name):
    return next(row for row in traces()[1]["results"] if row["case"] == name)


def log(row):
    lines = ["INT point " + k + " " + json.dumps(v) for k, v in row["points"].items()]
    lines.append(web.theme.TAG + json.dumps({k: row[k] for k in ("complete", "events", "network")}))
    return "\n".join(lines + [web.theme.PASS])


class PickerTests(unittest.TestCase):
    def test_same_case_across_initial_reference_and_candidate(self):
        path = ":frontend/tests/" + web.FILES["A"][0]
        for batch in ("001", "017", "018"):
            pin = read_pins(ROOT / f"integration/batches/{batch}.json")["main"]
            source = git(ROOT, "show", pin + path)
            block = source[
                source.index(b"test('chat: mobile attachment") : source.index(b"test('chat: text files stay")
            ]
            self.assertEqual(
                sha256(block).hexdigest(), "04adecd7049ebc369fabbe9ad66b31cb76a3536533954175f971be94119f7ae2"
            )
            self.assertEqual(sha256(source).hexdigest(), (picker if batch == "018" else web).FILES["A"][1])

    def test_scripts_rebuild_and_context_guard(self):
        pins = picker.fixed()
        self.assertEqual(picker.candidate(ROOT / "integration/batches/017.json"), pins)
        with self.assertRaises(ValueError):
            picker.candidate(ROOT / "integration/batches/015.json")
        for group, origin in (("A", pins["main"] + ":frontend"), ("D", pins[FE] + ":rust-frontend")):
            with TemporaryDirectory() as tmp:
                path = "tests/" + picker.FILES[group][0]
                test = Path(tmp) / path
                test.parent.mkdir(parents=True)
                test.write_bytes(git(ROOT, "show", origin + "/" + path))
                for name in picker.TASKS[group]:
                    _, script = picker.command(test, name)
                    self.assertEqual(digest(script), picker.SCRIPTS[name])
                if group == "A":
                    for key in workspace.INPUTS:
                        (Path(tmp) / key).write_bytes(git(ROOT, "show", origin + "/" + key))
                    self.assertEqual(workspace.command(test, "workspace")[0], web.JOBS["workspace"])
                    (Path(tmp) / "package.json").write_text("{}")
                    with self.assertRaises(ValueError):
                        workspace.command(test, "workspace")

    def test_public_receipts(self):
        public = json.loads(report.PUBLIC.read_bytes())
        rows = traces()
        self.assertEqual(len({row["attempt"] for row in rows}), 2)
        for group, row in zip("AD", rows, strict=True):
            proof = public["groups"][group]
            report.exact(row["pins"], picker.fixed())
            report.exact(row["batch"], public["batch"])
            report.exact(row["groups"], {group: dict(run=proof["run"], web=proof["frontendSha256"])})
            self.assertIs(row["serviceStarted"], False)
            self.assertEqual(row["runner"], digest(Path(picker.__file__)))
            report.exact(row["drivers"], picker.DRIVERS)
            self.assertEqual(row["state"], "finished")
            for name, item in zip(picker.TASKS[group], row["results"], strict=True):
                self.assertEqual(item["case"], name)
                self.assertEqual(item["script"], picker.SCRIPTS[name])
                self.assertEqual((item["engine"], item["view"]), web.BROWSER[group])
                self.assertEqual(item["attempt"], row["attempt"])
                self.assertEqual(item["state"], "passed")
                report.exact(item["exit"], 0)
                if group == "A":
                    report.exact(
                        item["tap"], dict(tests=1, **{"pass": 1}, fail=0, cancelled=0, skipped=0, todo=0)
                    )
                    self.assertIs(item["targetPassed"], True)
                    steps = [[phase, *size] for size in web.SIZES for phase in web.CHOOSER]
                    report.exact(item["steps"], steps if name == "picker" else [])
                elif "points" in item:
                    data, _ = report.parse(log(item), name, 0)
                    report.exact(data, {k: item[k] for k in data})

    def test_missing_receiver_event_and_early_acknowledgement(self):
        for kind in ("media", "select", "frame1", "frame2"):
            row = sample("hold")
            row["events"] = [event for event in row["events"] if event["kind"] != kind]
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                report.parse(log(row), "hold", 0)
        for key, value in (("preference", "system"), ("select", "dark"), ("us", 0)):
            row = sample("hold")
            row["points"]["early"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                report.parse(log(row), "hold", 0)
        row = sample("menu")
        row["network"].pop()
        with self.assertRaises(ValueError):
            report.parse(log(row), "menu", 0)
        row = sample("menu")
        row["points"]["applied"]["tint"] = "dark"
        with self.assertRaises(ValueError):
            report.parse(log(row), "menu", 0)

    def test_suite_failure_cannot_be_inferred_from_target(self):
        titles = [f"ok {i} - other" for i in range(1, 430)]
        titles[96] = "ok 97 - " + web.TEST + "\n  ---\n  duration_ms: 123.45\n  ..."
        titles[98] = "not ok 99 - error"
        titles[99] = "ok 100 - extra # SKIP"
        raw = (
            "\n".join(titles) + "\n# tests 429\n# pass 427\n# fail 1\n# cancelled 0\n# skipped 1\n# todo 0\n"
        )
        result, extra = report.parse(raw, "workspace", 1)
        self.assertIs(result["targetPassed"], True)
        self.assertEqual(result["tap"]["failedTests"], [99])
        self.assertEqual(extra["skippedTests"], [100])
        with self.assertRaises(ValueError):
            report.parse(raw, "workspace", 0)
        with self.assertRaises(ValueError):
            report.parse(raw.replace("ok 97 -", "ok 96 -"), "workspace", 1)
        with self.assertRaises(ValueError):
            report.parse(raw.replace(" # SKIP", ""), "workspace", 1)
