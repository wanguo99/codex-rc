"""INT-046. Reject missing, mixed, or out-of-order observations in synthetic reports."""

from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from batch import FE, ROOT, git, read_pins
import current_goals as goals
import preview_probe as probe


class PreviewTests(unittest.TestCase):
    def test_only_checked_copy_is_changed(self):
        pin = read_pins(ROOT / "integration/batches/017.json")[FE]
        names = goals.COMMON.keys() | goals.LIMITS.keys() | {probe.PEER}
        files = {name: git(ROOT, "show", pin + ":scripts/frontend_acceptance/" + name) for name in names}
        for group in ("B", "D"):
            with TemporaryDirectory() as tmp:
                src = Path(tmp)
                folder = src / "scripts/frontend_acceptance"
                folder.mkdir(parents=True)
                for name, data in files.items():
                    (folder / name).write_bytes(data)
                for wrong, jobs in (
                    ("C", ["clients", goals.DISMISSED]),
                    (group, ["clients", "goalcheck-proposal"]),
                ):
                    with self.assertRaises(ValueError):
                        probe.install(src, jobs, wrong)
                required = ["clients", goals.DISMISSED]
                peer = folder / probe.PEER
                peer.write_text("wrong")
                with self.assertRaises(ValueError):
                    probe.install(src, required, group)
                peer.write_bytes(files[probe.PEER])
                probe.install(src, required, group)
                self.assertIn(probe.OBSERVED, peer.read_text())
                self.assertIn("FE7-expired", peer.read_text())
                native = (folder / "goal_limits_pair.py").read_text()
                self.assertIn("self.verify_reads()", native)
                self.assertIn('assert self.calls("thread/goal/get")', native)
                self.assertIn("row.manageable = false", (folder / "goal_limits_pair.mjs").read_text())
                self.assertIn(probe.DISMISS, (folder / "goal_limits_pair.mjs").read_text())
                with self.assertRaises(ValueError):
                    probe.install(src, required, group)

    def test_receipts_and_events_are_paired(self):
        row = {"case": "clients"}
        values = {"replies": 4, "events": 15, "latestEvent": 23}
        for i, (suffix, status) in enumerate(zip("ABCD", (200, 200, 409, 200), strict=True)):
            values["sent" + suffix] = 5 * i + 1
            values["reply" + suffix] = 5 * i + 3
            values["status" + suffix] = status
            values["events" + suffix] = i * 3 + 1
        self.assertTrue(probe.assess(row, {"failureCounts": values}))
        for bad in (
            {"eventsB": 2},
            {"statusC": 200},
            {"sentD": 1},
            {"extra": 1},
            {"events": 0},
            {"replies": 3},
            {"latestEvent": 20},
        ):
            self.assertFalse(probe.assess(row, {"failureCounts": values | bad}))

    def test_reject_substitution_and_unexpected_write(self):
        row = {"case": goals.DISMISSED}
        values = dict(denied=1, unrelated=1, restored=1, goalReads=1, writes=0)
        self.assertTrue(probe.assess(row, {"failureCounts": values}))
        for bad in ({"denied": 0}, {"goalReads": 2}, {"restored": 0}, {"writes": 1}, {"writes": False}):
            self.assertFalse(probe.assess(row, {"failureCounts": values | bad}))
        for bad in (None, {}, 0, "error"):
            self.assertFalse(probe.assess(row, {"failureCounts": bad}))

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_old_same_url_is_skipped_and_routing_errors_are_rethrown(self):
        source = """
import assert from 'node:assert/strict'
import { restricted, startPeer } from './preview_pair.mjs'
const request = { method: () => 'GET' }
const stale = { method: () => 'GET' }
const page = {
  route(_url, action) { this.action = action },
  unrouteAll(options) { assert.equal(options.behavior, 'wait'); this.stopped = true },
}
const route = {request: () => request, abort: async () => { page.aborted = true }}
await restricted(page, '/targets', async () => {}, async (chosen) => {
  await page.action(route)
  assert.equal(chosen({ request: () => stale }), false)
  assert.equal(chosen({ request: () => request }), true)
})
assert.ok(page.stopped)
page.stopped = false
await assert.rejects(restricted(page, '/targets', async () => { throw Error('held fetch') }, async () => {
  await page.action(route)
}), /held fetch/)
assert.ok(page.stopped && page.aborted)
const initial = Promise.withResolvers()
page.goto = async () => {}
page.waitForResponse = () => initial.promise
await assert.rejects(startPeer(page, 'origin', 'api', async () => { throw Error('login') }), /login/)
// A second, late rejection must not become an unhandled process exit.
initial.reject(Error('browser closed'))
await new Promise((resolve) => setImmediate(resolve))
"""
        subprocess.run(
            ["node", "--unhandled-rejections=strict", "--input-type=module", "-e", source],
            cwd=Path(__file__).parent,
            timeout=10,
            check=True,
        )


if __name__ == "__main__":
    unittest.main()
