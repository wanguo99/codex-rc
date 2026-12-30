"""Pure offline checks for the 012 cross-target and directory-specific contrasts."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import scope_012 as lab
import scope_012_results as proof


def report(lane, label):
    _, engine, view, action, case = label.split("-", 4)
    narrow = view == "touch"
    checks = [
        dict(
            id=name,
            scope="private",
            input="touch" if narrow else "mouse",
            viewport=dict(width=390, height=844) if narrow else dict(width=1360, height=840),
            check=f"{lab.SCRIPTS}/{script}.mjs:{line}",
        )
        for name, script, line in proof.expected(lane, label)
    ]
    result = dict(backend="python", engine=engine, browserVersion=proof.ENGINES[engine], checks=checks)
    if lane == "scope":
        result.update(
            case=action,
            summary=case == "summary",
            serviceChecks=[
                dict(id="FE13.goalScope.native", check=f"{lab.SCRIPTS}/fe13_goal_scope_pair.py:71")
            ],
        )
    else:
        assert case == "late-batch"
        result.update(
            case=case,
            action=action,
            serviceChecks=[
                dict(id="FE13.upload.native", check=f"{lab.SCRIPTS}/fe13_upload_catalog_pair.py:135")
            ],
            files=dict(original=1, replacement=0, complete=1, turns=0, extra=0),
            ready=True,
        )
        for check in checks:
            if check["id"] == "FE13.upload.trace":
                check["scope"] = "请求 H086/H101/H086，H086 目录 原/原，延迟交付前上传 1，H101 回执 201"
    return result


class Scope012(unittest.TestCase):
    def test_exact_cli_grid(self):
        labels = []
        for lane, size in zip(lab.LANES, (12, 24, 78, 69), strict=True):
            tasks = lab.profiles(lane)
            self.assertEqual(len(tasks), size)
            for label in tasks:
                g, engine, view, _ = label.split("-", 3)
                browser, cmd = lab.arguments(lane, label)
                self.assertEqual(engine, browser)
                self.assertEqual(view == "touch", "--narrow" in cmd)
                if lane != "directory":
                    self.assertEqual(g, "B")
                    self.assertFalse(any(v.startswith("--rust") for v in cmd))
                if "-list-" in label:
                    self.assertEqual(view, "touch")
                if label.endswith("-late-batch"):
                    self.assertIn("picker", cmd)
                if "-confirmed-" in label:
                    self.assertIn(cmd[cmd.index("--case") + 1], ("changed", "stable"))
            labels += tasks
        self.assertEqual(len(set(labels)), 183)
        self.assertEqual(lab.profiles("directory"), lab.extra.labels("011"))
        for label in (
            "D-firefox-desktop-preview-summary",
            "B-webkit-desktop-list-late",
            "B-chromium-touch-confirmed-native",
            "B-chromium-touch-overflow-late-batch",
        ):
            for lane in lab.LANES:
                with self.assertRaises(ValueError):
                    lab.arguments(lane, label)

    def test_frozen_inputs_and_source_lines(self):
        lab.fingerprints()
        scripts = {}
        for lane in lab.LANES[1:]:
            for label in lab.profiles(lane):
                for _, name, line in proof.expected(lane, label):
                    if name not in scripts:
                        scripts[name] = (
                            lab.git(lab.ROOT, "show", f"{lab.BRANCH}:{lab.SCRIPTS}/{name}.mjs")
                            .decode()
                            .splitlines()
                        )
                    self.assertIn("check(", scripts[name][line - 1])
        self.assertNotEqual(
            lab.FIXTURES["registry_fixture.mjs"],
            "9ba8318d6dbbf039d83254fc238b4794260fa78e3476c468fdc7b5ec92f8bb0a",
        )

    def test_flag_summary_and_goal_read_order(self):
        for label in lab.profiles("scope"):
            raw = report("scope", label)
            row = proof.pair("scope", label, 0, json.dumps(raw), {})
            proof.validate_pair("scope", label, dict(row, exit=0))
            self.assertNotIn("private", json.dumps(row))
            self.assertEqual(row["checks"].count("FE8.H088.goal"), 3)
            self.assertEqual(row["checks"].count("FE8.H088.plan"), 3 if "-preview-" in label else 2)
            self.assertEqual("FE13.goalScope.summary" in row["checks"], label.endswith("summary"))
            for override in (
                dict(summary=not raw["summary"]),
                dict(serviceChecks=[]),
                dict(backend="rust"),
                dict(checks=raw["checks"][:-1]),
                dict(boundary={}),
            ):
                with self.assertRaises(ValueError):
                    proof.pair("scope", label, 0, json.dumps(raw | override), {})

    def test_late_second_receipt_and_sftp(self):
        label = "B-firefox-touch-picker-late-batch"
        raw = report("select", label)
        row = proof.pair("select", label, 0, json.dumps(raw), {})
        proof.validate_pair("select", label, dict(row, exit=0))
        for change in (
            dict(ready=False),
            dict(files=raw["files"] | dict(replacement=1)),
            dict(serviceChecks=[]),
        ):
            with self.assertRaises(ValueError):
                proof.pair("select", label, 0, json.dumps(raw | change), {})
        for key, value in (
            ("statuses", [409]),
            ("early", 0),
            ("calls", ["H086", "H101"]),
            ("directories", ["new", "old"]),
        ):
            bad = deepcopy(row)
            bad["trace"][key] = value
            with self.assertRaises(ValueError):
                proof.validate_pair("select", label, dict(bad, exit=0))

    def test_only_safe_failure_metadata_is_kept(self):
        label = "B-webkit-touch-picker-late-batch"
        raw = report("select", label)
        raw.update(failed="private", kind="assertion", line=379, serviceChecks=[], checks=raw["checks"][:-3])
        row = proof.pair("select", label, 1, json.dumps(raw), {})
        self.assertNotIn("private", json.dumps(row))
        self.assertFalse(row["native"])
        self.assertEqual(row["reason"], "assertion")
        self.assertEqual(row["trace"]["statuses"], [201])
        self.assertEqual(proof.pair("select", label, 1, "private", {})["reason"], "no-report")
        with self.assertRaises(ValueError):
            proof.pair("select", label, 0, json.dumps(raw), {})

    def test_transit_and_native_conflicts_are_not_late_successes(self):
        empty = dict(original=0, replacement=0, extra=0, turns=0, complete=0)
        rejected = proof.trace("请求 H086/H101，H086 目录 原，延迟交付前上传 0，H101 回执 409")
        proof.verify_upload("transit", empty, True, rejected)
        proof.verify_upload("native", empty, False, rejected)
        for case, ready in (("native", True), ("transit", False), ("late", True)):
            with self.assertRaises(ValueError):
                proof.verify_upload(case, empty, ready, rejected)
        for traffic in (rejected | dict(statuses=[201]), rejected | dict(calls=["H101", "H086"])):
            with self.assertRaises(ValueError):
                proof.verify_upload("transit", empty, True, traffic)

    def test_stable_requires_one_control_per_upload_after_publication(self):
        saved = dict(original=1, replacement=0, complete=1, extra=0, turns=0)
        traffic = proof.trace(
            "请求 operations/H086/H086/H101，H086 目录 原/原，延迟交付前上传 0，H101 回执 201"
        )
        proof.verify_upload("stable", saved, None, traffic)
        extra = proof.trace(
            "请求 operations/H086/H086/H086/H101，H086 目录 原/原/原，延迟交付前上传 0，H101 回执 201"
        )
        with self.assertRaises(ValueError):
            proof.verify_upload("stable", saved, None, extra)

    def test_only_retest_failures_in_original_order(self):
        labels = lab.profiles("directory")
        rows = {k: dict(result="reselect") for k in labels}
        for k, result in zip(
            (labels[8], labels[2], labels[0]), ("changed-directory", "unobserved", "unconfirmed"), strict=True
        ):
            rows[k]["result"] = result
        self.assertEqual(proof.failures("directory", rows), [labels[0], labels[2], labels[8]])
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "source.json").write_text(json.dumps(dict(lane="directory", retry=False)))
            (folder / "outcomes.jsonl").write_text("")
            with self.assertRaises(ValueError):
                proof.readout(folder, "directory", {}, labels)
            with self.assertRaises(ValueError):
                proof.readout(folder, "directory", {}, labels, True)


if __name__ == "__main__":
    unittest.main()
