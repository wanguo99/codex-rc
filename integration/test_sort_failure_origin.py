"""Exercise report boundaries without private artefacts, a browser or any service."""

import copy
import json
from subprocess import CompletedProcess
import unittest

import rank_confirm_probe as fixture
import sort_failure_origin as driver
import sort_failure_origin_results as result


def published():
    return result.read(result.PUBLIC / "023/sort-failure-origin.json")


class Origin(unittest.TestCase):
    def test_attempts_remain_separate(self):
        attempts = result.history()
        self.assertEqual(attempts, published()["attempts010"])
        self.assertEqual(attempts["first"]["stdoutBytes"], 3354)
        self.assertEqual(attempts["repeat"]["stdoutBytes"], 0)
        self.assertIsNone(attempts["repeat"]["node"])
        self.assertNotEqual(attempts["repeat"]["parentStderr"], attempts["setup"]["parentStderr"])

    def test_guard_preserves_failure_await_and_lines(self):
        script = fixture.projected()[fixture.JS]
        after = driver.guard(script)
        self.assertTrue(after.splitlines()[41].endswith(driver.HANDLED.encode()))
        self.assertIn(b"await (await initial).json()", script.splitlines()[44])
        self.assertEqual(script.splitlines()[42:], after.splitlines()[42:])

    def test_missing_report_does_not_mean_navigation_failed(self):
        control = published()["isolatedRefusal"]
        self.assertTrue(driver.contrast(result.control(control)))
        for group, key, value in (
            ("original", "initial", False),
            ("original", "bytes", 1),
            ("guard", "exit", 0),
            ("guard", "report", {}),
            ("guard", "stderrPresent", True),
        ):
            bad = copy.deepcopy(control)
            bad[group][key] = value
            self.assertFalse(driver.contrast(bad))
            with self.assertRaises(ValueError):
                result.control(bad)

    def test_never_publish_exception_body_or_bad_json(self):
        for raw in (b"unexpected", b"[]", b'{"browserVersion":"unexpected","checks":["unexpected"]}'):
            output = driver.outcome(CompletedProcess([], 1, raw, b"unexpected"))
            self.assertNotIn("unexpected", json.dumps(output))

    def test_only_python_saved_reached_the_observer(self):
        asset = "sessionPreferences-test.js"
        lines = [
            "Python saved",
            f"AssertionError [ERR_ASSERTION]: visible reply did not reach markSeen in /assets/{asset}",
            "    at readTwice (file:///scripts/rust_order_seen.mjs:83:16)",
            "    at async run (file:///scripts/rust_order_seen.mjs:207:3)",
            "rust_diff.CheckFailed: ('Chromium', 'read-twice')",
        ]
        data = published()["orderSeen018"]
        self.assertEqual(result.failed_case(lines, asset), data["initial"]["cases"])
        self.assertTrue(all(r["state"] == "passed" for r in data["repeat"]["cases"]))
        for index, text in ((0, "Rust saved"), (0, "Python failed"), (1, "other"), (2, ""), (3, ""), (4, "")):
            with self.assertRaises(ValueError):
                result.failed_case(lines[:index] + [text] + lines[index + 1 :], asset)

    def test_published_traces_match_final_write_and_readbacks(self):
        for number in ("022", "023"):
            root = result.PUBLIC / number / "order"
            timings = result.read(root / "timing.json")
            for group, proof in published()["confirm" + number].items():
                label = f"{group}-ranks-confirm-chromium-touch"
                if number == "022":
                    tail = timings["confirm"][label]["tail"]
                else:
                    [tail] = [r["tail"] for r in timings["observations"]["confirm"] if r["input"] == label]
                self.assertEqual(tail[1][2:], ["failed", proof["dropped"]])
                self.assertEqual(
                    [e[3] for e in tail if e[2] == "response"],
                    proof["pageResponses"] + proof["fixtureResponses"],
                )

    def test_three_failures_used_the_same_browser_and_service_checks(self):
        from batch import BE, FE, ROOT, git, read_pins

        pins = [read_pins(ROOT / "integration/batches" / (n + ".json")) for n in ("006", "017", "018")]
        for side, path in (
            (BE, "scripts/rust_order_seen.mjs"),
            (BE, "scripts/test_rust_order_seen.py"),
            (FE, "rust-frontend/src/features/catalog/useCatalogActions.ts"),
        ):
            versions = {git(ROOT, "show", p[side] + ":" + path) for p in pins}
            self.assertEqual(len(versions), 1, path)
