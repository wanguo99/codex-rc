"""INT-045. Preserve preflight controls and reject wrong receipts and writes."""

from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from batch import FE, ROOT, git, read_pins
import cancel_recheck as probe
import current_goals as goals


class CancelTests(unittest.TestCase):
    def test_success_needs_the_complete_sequence(self):
        values = dict(status=200, aborted=1, fresh=1, writes=0)
        for case, label in probe.LABELS.items():
            checks = [*goals.PREFIX, label, "W19-575", "W19-576", "FE8.intents", "FE3.account.scope"]
            row = dict(case=case, checks=checks)
            report = {"failureCounts": values}
            self.assertTrue(probe.assess(row, report))
            self.assertFalse(probe.assess(row | {"checks": checks[:-1]}, report))
            self.assertFalse(probe.assess(row | {"checks": checks[:4] + checks[5:]}, report))
            self.assertEqual(
                probe.assess(row, {"failureCounts": values | {"aborted": 0}}), case == probe.OBSERVED
            )
            for bad in ({"writes": 1}, {"status": 403}, {"aborted": True}, {"fresh": 0}):
                self.assertFalse(probe.assess(row, {"failureCounts": values | bad}))

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_pinned_copy_and_native_guards(self):
        pin = read_pins(ROOT / "integration/batches/017.json")[FE]
        names = goals.COMMON.keys() | goals.PREFLIGHT.keys()
        files = {name: git(ROOT, "show", pin + ":scripts/frontend_acceptance/" + name) for name in names}
        for case in (*probe.LABELS, goals.TRANSPORT):
            with TemporaryDirectory() as tmp:
                src = Path(tmp)
                folder = src / "scripts/frontend_acceptance"
                folder.mkdir(parents=True)
                for name, raw in files.items():
                    (folder / name).write_bytes(raw)
                with self.assertRaises(ValueError):
                    probe.install(src, ["clients", case, "unknown"], "D")
                probe.install(src, ["clients", case], "D")
                js = (folder / "goal_preflight_pair.mjs").read_text()
                py = (folder / "goal_preflight_pair.py").read_text()
                self.assertIn("self.verify_reads()", py)
                self.assertIn("[THREAD] * 3", py)
                self.assertIn('self.goal["updatedAt"] == 102', py)
                self.assertIn("await page.waitForTimeout(150)", js)
                self.assertIn("await page.waitForTimeout(320)", js)
                self.assertEqual("'W19-256'" in js, case == goals.TRANSPORT)
                self.assertEqual("route.abort('aborted')" in js, case == probe.CONTROL)
                subprocess.run(["node", "--check", "--input-type=module"], input=js, text=True, check=True)

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_same_url_prior_read_and_failure_order(self):
        pin = read_pins(ROOT / "integration/batches/017.json")[FE]
        source = git(ROOT, "show", pin + ":scripts/frontend_acceptance/goal_preflight_pair.mjs").decode()
        text = probe.inject(source, probe.BACKGROUND)
        method = text[text.index("  async function preflight") : text.index("  await select('恢复目标')")]
        setup = """
import assert from 'node:assert/strict'
const api = '/', control = '/control', recent = '/recent', target = 'a', id = 'b', epoch = 'c', ids = []
const original = { targetId: target, epoch, thread: { attached: true, id, collaborationMode: 'plan', modeRevision: 2 } }
const request = () => ({ url: () => control, method: () => 'GET' })
const response = (q, data) => ({ request: () => q, json: async () => data, ok: () => true, status: () => 200, headers: () => ({}) })
async function run(overrides = {}, errorText = 'net::ERR_ABORTED') {
  const chosen = { ...request(), failure: () => ({errorText}) }
  const originalReply = response(chosen,original)
  const select = async () => {}
  const signal = async () => {}
  const events = {}
  const counts = []
  const recordFailureCounts = x => counts.push(x)
  const page = {
    on(name, handler) { events[name] = handler },
    off(name) { delete events[name] },
    waitForTimeout: async () => {},
    route: async (url, handler) => {
      events.request(request())
      await handler({ request: () => chosen, fetch: async () => originalReply, fulfill: async () => {} })
    },
    waitForResponse(filter) {
      if (filter === recent) return response(request(),{ items:[] })
      if (filter === api+'targets') return response(request(),{ items:[{id: target, manageable:true, connectionState:'online'}] })
      const stale = request()
      const newer = request()
      events.request(newer)
      events.requestfailed(stale)
      assert.equal(filter(response(newer,original)),false)
      events.requestfailed(chosen)
      assert.equal(filter(response(stale,original)),false)
      assert.equal(filter(originalReply),false)
      const answer = response(newer,{...original,...overrides})
      assert.equal(filter(answer),true)
      return answer
    }
  }
"""
        execute = """
  await preflight('plan','确认恢复目标')
  assert.deepEqual(counts,[{status:200,aborted:1,fresh:1,writes:0}])
  assert.deepEqual(events,{})
}
await run()
await assert.rejects(run({targetId:'other'}),/invalid preflight/)
await assert.rejects(run({thread:{...original.thread,modeRevision:3}}),/unverified control/)
await assert.rejects(run({},'net::ERR_FAILED'),/unexpected failure/)
"""
        subprocess.run(["node", "--input-type=module"], input=setup + method + execute, text=True, check=True)


if __name__ == "__main__":
    unittest.main()
