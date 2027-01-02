"""INT-008. Keep the 017 checks and require actual upload, cancel, retry and native evidence."""

import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from batch import FE, ROOT, git, read_pins
import removal_recheck as probe
import replay_trace


class RemovalTests(unittest.TestCase):
    def test_frozen_replay_against_builds_and_request_ids(self):
        matrix = json.loads((ROOT / "docs/acceptance/017/matrix.json").read_bytes())
        path = ROOT / "docs/issues/recheck-removal.jsonl"
        inputs = {}
        for row in map(json.loads, path.read_bytes().splitlines()):
            group = row["group"]
            key = (group, row["engine"], row["view"], row["case"])
            self.assertNotIn(key, inputs)
            self.assertEqual(row["batch"], matrix["batch"])
            self.assertEqual(row["run"], matrix["groups"][group]["run"])
            self.assertEqual((row["state"], row["passed"], row["exit"]), ("passed", True, 0))
            inputs[key] = row["attempt"]
            if row["case"] == "clients":
                continue
            self.assertEqual(row["fixture"], probe.HANDOFF)
            self.assertEqual(inputs[(*key[:3], "clients")], row["attempt"])
            retry = row["counts"]["retry"]
            self.assertEqual(
                row["counts"], dict(uploads=9, retry=retry, cancelled=1, confirmed=1, saved=retry)
            )
            self.assertEqual(retry, 409 if group == "B" else 201)
            self.assertEqual([x for x in row["checks"] if x in probe.REQUIRED], probe.REQUIRED)
            writes = {}
            for _, device, event, serial, *item in replay_trace.check(row["http"], successful=True):
                index = device, serial
                if event == "request":
                    if item[0] in ("H101", "H096"):
                        writes[index] = [item[0]]
                elif index in writes:
                    writes[index].append("failed" if event == "failed" else item[0])
            outcomes = [422, 201, 201, 409, 201, 201, 409, "failed", retry]
            self.assertEqual(list(writes.values()), [["H101", v] for v in outcomes] + [["H096", 200]])
        self.assertEqual(
            set(inputs),
            {
                (g, e, v, c)
                for g in "BD"
                for e in ("chromium", "firefox", "webkit")
                for v in ("desktop", "touch")
                for c in ("clients", "removal")
            },
        )

    def test_legacy_inputs_and_supplements(self):
        folder = ROOT / "docs/acceptance/017"
        old = [
            row
            for row in map(json.loads, (folder / "priority.jsonl").read_bytes().splitlines())
            if row["case"] == "uploads"
        ]
        self.assertEqual(len(old), 24)
        for row in old:
            self.assertFalse(row["passed"])
            self.assertEqual((row["failure"], row["line"], row["reason"]), ("W16-167", 100, "timeout"))
        for name in ("removal", "removal-staged"):
            rows = json.loads((folder / (name + ".json")).read_bytes())["profiles"]
            self.assertEqual(len(rows), 12)
            self.assertEqual(
                {(row["group"], row["engine"], row["view"]) for row in rows},
                {
                    (g, e, v)
                    for g in "BD"
                    for e in ("chromium", "firefox", "webkit")
                    for v in ("desktop", "touch")
                },
            )
            for row in rows:
                self.assertTrue(row["passed"])
                self.assertTrue({"W16-230", "W16-228", "W16-229"} <= set(row["checks"]))
                self.assertNotIn("W16-192", row["checks"])
                client, storage = row["client"], row["storage"]
                self.assertTrue(client["draft"] and client["removal"]["finished"])
                self.assertEqual(client["removal"]["percent"], [100, 100])
                self.assertEqual(client["statuses"], [201])
                self.assertTrue(storage["verified"] and storage["originalExact"] == 1)
                self.assertEqual(storage["changed"], 0)
                self.assertEqual(storage["starts"], 0)
                if name == "removal-staged":
                    held = storage["held"]
                    self.assertEqual([x["action"] for x in held], ["inflight", "removed"])
                    self.assertTrue(
                        all(
                            x["partExact"] == 1 and x["finalFiles"] == 0 and x["elapsedMs"] < 3000
                            for x in held
                        )
                    )

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_pinned_fixtures_only(self):
        pin = read_pins(probe.INPUT)[FE]
        with TemporaryDirectory() as tmp:
            src = Path(tmp)
            folder = src / "scripts/frontend_acceptance"
            folder.mkdir(parents=True)
            for name in probe.FILES:
                (folder / name).write_bytes(git(ROOT, "show", pin + ":scripts/frontend_acceptance/" + name))
            for jobs, group in ((["clients", "uploads"], "B"), (["clients", probe.CASE], "C")):
                with self.assertRaises(ValueError):
                    probe.install(src, jobs, group)
            probe.install(src, ["clients", probe.CASE], "B")
            for path in folder.iterdir():
                if path.suffix == ".py":
                    compile(path.read_text(), path.name, "exec")
                else:
                    subprocess.run(["node", "--check", path], check=True)
            self.assertIn("assert saved == [counts", (folder / "fe11_uploads_pair.py").read_text())
            self.assertIn("await asyncio.sleep(3)", (folder / "attachment_pair.py").read_text())
            script = (folder / "project_upload_pair.mjs").read_text()
            self.assertIn("await delay(3200)", script)
            self.assertIn("res.request() !== uploads.at(-1)", script)
            with self.assertRaises(ValueError):
                probe.install(src, ["clients", probe.CASE], "D")

    def test_missing_stage_wrong_file_and_extra_writes(self):
        for group, drift in (("D", "FE11.uploads.drift"), ("B", "FE6.3.directory.changed")):
            checks = [drift, *probe.REQUIRED]
            checks = ["other"] * (84 - len(checks)) + checks
            row = dict(case=probe.CASE, group=group, view="desktop", checks=checks)
            page = dict(input="mouse", viewport=dict(width=1360, height=840))
            for retry in (409, 201):
                expected = dict(uploads=9, retry=retry, saved=retry, cancelled=1, confirmed=1)
                report = dict(failureCounts=expected, checks=[page] * 83)
                self.assertTrue(probe.assess(row, report))
                self.assertFalse(probe.assess(row | {"view": "touch"}, report))
                for bad in (
                    {"saved": 201 if retry == 409 else 409},
                    {"uploads": 10},
                    {"confirmed": 2},
                    {"cancelled": 0},
                    {"confirmed": True},
                ):
                    self.assertFalse(probe.assess(row, report | {"failureCounts": expected | bad}))
                for missing in [
                    drift,
                    "INT-008.staged",
                    "INT-008.received.file.draft",
                    "W16-216.xhr",
                    "W16-192",
                    "FE11.uploads.native",
                ]:
                    changed = ["other" if x == missing else x for x in checks]
                    self.assertFalse(probe.assess(row | {"checks": changed}, report))


if __name__ == "__main__":
    unittest.main()
