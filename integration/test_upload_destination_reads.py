"""Offline caller classification checks. No browser, target or service."""

import subprocess
import unittest

import upload_destination_reads as diagnostic


class Reads(unittest.TestCase):
    def test_native_async_order_and_change(self):
        code = (
            diagnostic.JS.read_text()
            + """
import assert from 'node:assert/strict'
let callback
const window = {addEventListener(name,handler,phase){
  assert.equal(name,'change')
  assert.equal(phase,true)
  callback=handler
}}
const v=watchReads()
const initial=v.begin(['/control'],false,false).row
const paired=v.begin(['/operations?threadId=synthetic'],false,false).companion
assert.equal(initial.phase,'before')
assert.equal(initial,paired)
assert.equal(initial.paired,true)
await Promise.resolve()
const ignored=v.begin(['/operations'],false,false).companion
assert.equal(ignored,undefined)
callback({target:{type:'radio',files:[]}})
assert.equal(v.counters.choices,0)
assert.equal(v.begin(['/control'],true,false).row.phase,'picker')
const event={eventPhase:2,target:{type:'file',files:[{}]}}
callback(event)
const input=v.begin(['/control'],true,false).row
assert.equal(input.phase,'change')
event.eventPhase=0
await Promise.resolve()
assert.equal(v.begin(['/operations'],true,false).companion,undefined)
assert.equal(input.paired,false)
assert.equal(v.begin(['/control'],true,true).row.phase,'after')
assert.equal(v.counters.choices,1)
assert.equal(v.counters.reads.length,4)
assert.ok(!JSON.stringify(v.counters).includes('synthetic'))
"""
        )
        subprocess.run(
            ["node", "--input-type=module", "-"],
            input=code.encode(),
            env={"PATH": "/usr/bin:/bin"},
            timeout=6,
            check=True,
        )

    def test_fixed_source_and_diagnostics(self):
        self.assertEqual(diagnostic.original()["number"], "010")
        self.assertEqual(diagnostic.binding()["pilot"], diagnostic.PILOT_SHA)
        for k in diagnostic.CASES:
            for name in diagnostic.projected(k):
                self.assertRegex(name, r"^[a-z0-9_]+_pair\.(?:py|mjs)$")
            py, js = diagnostic.projected(k).values()
            compile(py, "synthetic", "exec")
            self.assertEqual(b"!row.paired" in js, k == "standalone")
            self.assertNotIn(b"setDefaultTimeout", js)
            self.assertNotIn(b"route.fulfill", js)
            self.assertIn(b"await note.waitFor()", js)
            subprocess.run(
                ["node", "--input-type=module", "--check", "-"],
                input=js,
                env={"PATH": "/usr/bin:/bin"},
                timeout=6,
                check=True,
            )

    def test_reject_shifted_labels_and_unobserved_sibling(self):
        row = dict.fromkeys(diagnostic.FLAGS, False)
        row.update(phase="change", held=True, received=True)
        stats = dict(held=1, queuedReads=0)
        diagnostic.counts(dict(choices=1, reads=[row]), stats, "standalone")
        for edit in (
            dict(phase="before"),
            dict(paired=True),
            dict(queued=True),
            dict(held=False),
            dict(queuedCompanion=True),
            dict(url="other"),
        ):
            with self.assertRaises(ValueError):
                diagnostic.counts(dict(choices=1, reads=[row | edit]), stats, "standalone")
        with self.assertRaises(ValueError):
            diagnostic.counts(
                dict(choices=1, reads=[row | dict(paired=True, queuedCompanion=True)]), stats, "first"
            )
