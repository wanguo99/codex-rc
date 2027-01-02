"""Prove the pending response is observed early and remains mandatory."""

import json
import subprocess
import unittest

from batch import ROOT, git, read_pins
import waits_022 as waits


class PendingResponseTests(unittest.TestCase):
    def test_early_error_retains_identity_and_is_not_swallowed(self):
        program = (
            waits.EARLY
            + """
        import assert from 'node:assert/strict'
        const early = Error('private rejection')
        const read = heldResponse(Promise.reject(early))
        await new Promise(resolve => setImmediate(resolve))
        await assert.rejects(read(), error => error === early)
        const value = {status: 409}
        assert.equal(await heldResponse(Promise.resolve(value))(), value)
        console.log(JSON.stringify({checked:true}))
        """
        )
        result = subprocess.run(
            ["node", "--unhandled-rejections=strict", "--input-type=module"],
            input=program,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(result.stderr, "")
        self.assertEqual(json.loads(result.stdout), {"checked": True})

    def test_rejects_changed_scripts(self):
        for name in waits.SOURCES:
            with self.subTest(name=name), self.assertRaises(ValueError):
                waits.adapt("another input", name, "normal")

    def test_only_intended_wait_changes(self):
        pins = read_pins(ROOT / "integration/batches/022.json")
        revision = pins["feature/rust-rc-frontend"]
        for name in waits.SOURCES:
            body = git(ROOT, "show", f"{revision}:scripts/frontend_acceptance/{name}.mjs").decode()
            before, after, normal = (waits.adapt(body, name, m) for m in ("before", "after", "normal"))
            for transformed in (before, after, normal):
                self.assertEqual(
                    transformed.count("page.waitForResponse("), body.count("page.waitForResponse(")
                )
                self.assertEqual(transformed.count("check("), body.count("check("))
                self.assertEqual(transformed.count("timeout"), body.count("timeout"))
            self.assertNotIn("synthetic navigation failure", normal)
            self.assertNotIn("heldResponse", before)
            if name == "registry_fixture":
                self.assertEqual(before, body)
                self.assertEqual(after, normal)
            else:
                self.assertEqual(
                    after.replace(
                        "throw new Error('synthetic navigation failure')", "await page.goto(origin)"
                    ),
                    normal,
                )
            with self.assertRaises(ValueError):
                waits.adapt(body, name, "unknown")


class ArchiveTests(unittest.TestCase):
    def test_false_green_and_displaced_error(self):
        import waits_022_results as reader

        folder = reader.ARCHIVE / "waits"
        info = json.loads((folder / "runs.json").read_text())["attempts"]
        rows = list(map(json.loads, (folder / "paired.jsonl").read_text().splitlines()))
        self.assertEqual(len(rows), 12)
        for mode in ("before", "after", "normal"):
            selected = [r for r in rows if r["attempt"] == info[mode]["attempt"]]
            self.assertEqual(len(selected), 4)
            for item in selected:
                reader.verdict(mode, item)
                wrong = (
                    {"state": "passed"}
                    if mode == "before"
                    else ({"line": 777} if mode == "after" else {"exit": 1})
                )
                with self.assertRaises(ValueError):
                    reader.verdict(mode, item | wrong)

    def test_other_page_does_not_supply_cause(self):
        from waits_022_results import timing

        self.assertEqual(
            timing([[0, 1, "request", 1, "H045"], [1, 1, "response", 1, 409], [2, 2, "console"]]), [[2, 2]]
        )
        with self.assertRaises(ValueError):
            timing([[1, 1, "request", 1, "private"]])
