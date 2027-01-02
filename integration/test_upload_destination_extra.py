"""Purely offline tests for document binding, event delivery, and in-between writes."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import subprocess
import unittest

import upload_destination as base
import upload_destination_extra as lab
import upload_destination_extra_results as extra
import upload_destination_results as primary
from test_upload_destination import fake, raw, SERVED


def example(label):
    g, _, _, case = label.split("-")
    report, saved = fake(g + "-chromium-desktop-stable")
    over = case in ("offer", "waiting", "confirmed")
    holding = case in ("confirmed", "cancel")
    visible = case in ("waiting", "confirmed")
    midway = case == "between"
    moved = midway or visible
    sizes = [1048577] if case == "offer" else ([15] if midway else [])
    sequence = (["old"] if holding else []) + ["post"] * len(sizes) + (["new"] if midway else [])
    saved.update(
        case=case,
        steps=2 + int(moved),
        previousReads=2 - int(moved),
        currentReads=2 * int(moved),
        original=len(sizes),
        originalExact=len(sizes),
    )
    state = dict(
        sameScope=True,
        held=int(holding),
        released=int(holding),
        queuedEvents=int(midway),
        queuedReads=0,
        movedControl=int(midway),
        movedCatalog=int(visible),
        sequence=sequence,
        sentSizes=sizes,
    )
    page = dict(
        case=case,
        group=g,
        draft=True,
        attempts=len(sizes),
        exactReceipts=len(sizes),
        statuses=[201] * len(sizes),
        firstStored=midway,
        cancelNotice=case == "cancel",
        changedNotice=case in ("between", "confirmed"),
        successNotice=case == "offer",
        confirmDisabled=case == "waiting",
        cancelEnabled=case in ("cancel", "waiting"),
        transport=state,
    )
    if not over and case != "cancel":
        page["successNotice"] = False
    for i, (key, line) in enumerate(extra.STEPS.items()):
        script = "registry_fixture.mjs" if i == 5 else lab.SCRIPT
        report["checks"][i].update(
            id=key, check=f"scripts/frontend_acceptance/{script}:{line}", scope=page if not i else "skipped"
        )
    return report, saved


class Additional(unittest.TestCase):
    def test_frozen_phases_and_profile_selection(self):
        for number, groups, count in (("010", "ABCD", 16), ("011", "BD", 12)):
            _, metadata = lab.public(number)
            self.assertEqual(sorted(metadata["groups"]), list(groups))
            self.assertEqual(len(set(lab.labels(number))), count)
        self.assertNotEqual(lab.MATRIX, base.MATRIX)
        self.assertNotEqual(lab.FREEZE, base.FREEZE)

    def test_script_references_and_unmodified_upload(self):
        scripts = lab.projected()
        lines = scripts[lab.SCRIPT].decode().splitlines()
        for step, line in extra.STEPS.items():
            if step.startswith("INT."):
                self.assertEqual(lines[line - 1].strip(), "check(")
                self.assertEqual(lines[line].strip(), f"'{step}',")
        self.assertNotIn(b"route.fulfill", scripts[lab.SCRIPT])
        self.assertIn(b"await probe(", scripts[lab.PYTHON])
        subprocess.run(
            ["node", "--input-type=module", "--check", "-"],
            input=scripts[lab.SCRIPT],
            check=True,
            timeout=5,
            env={"PATH": "/usr/bin:/bin"},
        )

    def test_first_load_handler_called_once_with_its_original_response(self):
        script = (
            (lab.HERE / "upload_destination_extra.mjs").read_text().split("async function exercise", 1)[0]
        )
        script += """
import assert from 'node:assert/strict'
const window = {destinationGate:{pause(){this.paused=true}}}
class File {size=15;name='first.bin'}
class XMLHttpRequest {send(body){return body}}
const xhr = new XMLHttpRequest()
const gate=window.destinationGate
const file=new File()
const evt={}
let called=0
xhr.onload=function(e){assert.equal(e,evt);assert.equal(this,xhr);called++}
xhr.status=201
const response = xhr.response={size:file.size,name:file.name}
holdFirstReceipt()
assert.equal(xhr.send(file),file)
xhr.onload(evt)
assert.equal(called,0)
assert.equal(gate.firstReady,true)
assert.equal(gate.paused,true)
gate.nextFile()
gate.nextFile()
assert.equal(called,1)
assert.equal(xhr.response,response)
assert.equal(gate.allowControl,true)
"""
        subprocess.run(
            ["node", "--input-type=module", "-"],
            input=script,
            text=True,
            check=True,
            timeout=5,
            env={"PATH": "/usr/bin:/bin"},
        )

    def test_expected_cases_and_missing_byte_verification(self):
        expected = dict(
            offer="confirmed-original",
            waiting="blocked-offer",
            confirmed="reselect",
            cancel="cancelled",
            between="stopped-between",
        )
        for key, status in expected.items():
            label = "B-chromium-desktop-" + key
            report, host = example(label)
            observed = extra.observation(label, 0, raw(report, host), SERVED)
            self.assertEqual(observed["result"], status)
            self.assertNotIn("skipped", json.dumps(observed))
            with self.assertRaises(ValueError):
                extra.observation(label, 0, raw(report, host | dict(steps=True)), SERVED)
            self.assertEqual(extra.observation(label, 1, raw(report, host), SERVED)["result"], "unobserved")

    def test_mid_batch_second_moved_or_unknown(self):
        label = "A-chromium-desktop-between"
        report, host = example(label)
        page = report["checks"][0]["scope"]
        reordered = page | dict(transport=page["transport"] | dict(sequence=["new", "post"]))
        with self.assertRaises(ValueError):
            extra.verdict("A", "between", reordered, host)
        with self.assertRaises(ValueError):
            extra.verdict("A", "between", page, host | dict(originalExact=0))
        page.update(attempts=2, exactReceipts=2, statuses=[201, 201], successNotice=True, changedNotice=False)
        page["transport"].update(sentSizes=[15, 16], sequence=["post", "post"], movedControl=0)
        self.assertEqual(extra.verdict("A", "between", page, host), "storage-mismatch")
        saved = host | dict(changed=1, changedExact=1)
        self.assertEqual(extra.verdict("A", "between", page, saved), "changed-directory")
        with self.assertRaises(ValueError):
            extra.verdict("A", "between", page | dict(firstStored=False), saved)
        with self.assertRaises(ValueError):
            extra.verdict("A", "between", page | dict(secret="private"), saved)

    def test_stale_offer_needs_cancel_and_confirmation_disabled(self):
        report, host = example("D-chromium-desktop-waiting")
        page = report["checks"][0]["scope"]
        self.assertEqual(
            extra.verdict("D", "waiting", page | dict(confirmDisabled=False), host), "still-enabled"
        )
        self.assertEqual(extra.verdict("D", "waiting", page | dict(cancelEnabled=False), host), "unconfirmed")
        with self.assertRaises(ValueError):
            extra.verdict("D", "waiting", page, host | dict(currentReads=1))

    def test_ledger_validates_order_and_distinct_experiments(self):
        data = dict(history=[], attempts=[])
        for i, subset in enumerate((base.FIRST, primary.MORE, base.FIRST)):
            obs = {k: dict(log="a" * 64, exit=0, result="generated") for k in subset}
            ledger = "".join(
                json.dumps(dict(label=k, log="a" * 64, exit=0), sort_keys=True) + "\n" for k in subset
            )
            ts = datetime(2000, 1, i + 1, tzinfo=timezone.utc)
            data["attempts"].append(obs)
            data["history"].append(
                dict(
                    phase=primary.phase(i),
                    startUtc=ts.isoformat(),
                    endUtc=(ts + timedelta(minutes=1)).isoformat(),
                    ledger=sha256(ledger.encode()).hexdigest(),
                )
            )
        primary.verify_history(data, False)
        for kind in ("partial", "same", "other"):
            bad = deepcopy(data)
            if kind == "partial":
                bad["attempts"].pop()
            elif kind == "same":
                bad["history"][-1]["startUtc"] = bad["history"][0]["startUtc"]
            else:
                bad["attempts"][0][base.FIRST[0]]["exit"] = 1
            with self.assertRaises(ValueError):
                primary.verify_history(bad, False)

    def test_public_results_if_collected(self):
        for number, filename in (
            ("010", "upload-destination-extra.json"),
            ("011", "upload-destination.json"),
        ):
            path = lab.ROOT / "docs/acceptance" / number / filename
            if path.exists():
                data = json.loads(path.read_bytes())
                extra.validate(number, data)
                with self.assertRaises(ValueError):
                    extra.validate(number, data | dict(source=data["source"] | dict(matrix="other")))


if __name__ == "__main__":
    unittest.main()
