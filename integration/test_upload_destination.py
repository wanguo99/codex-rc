"""Offline examples for same-thread upload receipts. No browser, user or service is contacted."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

import upload_destination as lab
import upload_destination_results as results
from upload_destination_probe import FILES, storage

SERVED = dict(
    publicFiles=2, compressedFiles={"gzip": 1, "br": 1}, manifestSha256="1" * 64, compressedSha256="2" * 64
)


def fake(label):
    """Exercise all receipt classes using controlled, fictional counts."""
    group, engine, view, case = label.split("-")
    current = group in "BD"
    stable, visible = case == "stable", case == "visible"
    hold = int(current and not stable)
    stopped = current and visible
    posts = 2 if stable else int(not stopped)
    sizes = [len(b) for b in FILES.values()][:posts]
    sequence = ["old"] * hold + ["post"] * posts
    if stable and current:
        sequence = ["old", "post", "old", "post"]
    common = dict(group=group, case=case)
    page = dict(
        **common,
        attempts=posts,
        exactReceipts=posts,
        draft=True,
        statuses=[201] * posts,
        visibleBefore=visible,
        catalogBefore=int(visible),
        controlsBefore=0,
        successNotice=not stopped,
        changedNotice=stopped,
        transport=dict(
            sequence=sequence,
            sameScope=True,
            sentSizes=sizes,
            movedControl=0,
            movedCatalog=int(visible),
            queuedReads=0,
            queuedEvents=int(case == "late"),
            held=hold,
            released=hold,
        ),
    )
    host = dict(
        **common,
        verified=True,
        steps=2 if stable else 3,
        errors=0,
        previousReads=2 if stable else 1,
        currentReads=0 if stable else 2,
        pendingReads=0 if stable else 1,
        resumes=1,
        threadStarts=0,
        starts=0,
        steers=0,
        interrupts=0,
        answers=0,
        original=2 if stable else 0,
        originalExact=2 if stable else 0,
        changed=0 if stable else posts,
        changedExact=0 if stable else posts,
    )
    checks = []
    for step, line in results.CHECKS.items():
        script = "registry_fixture" if step == "FE3.account.scope" else "upload_destination_pair"
        checks.append(
            dict(
                id=step,
                check=f"scripts/frontend_acceptance/{script}.mjs:{line}",
                scope=page if not checks else "private text ignored",
                input="touch" if view == "touch" else "mouse",
                viewport=dict(width=390, height=844) if view == "touch" else dict(width=1360, height=840),
            )
        )
    browser = dict(
        backend="python" if group in "AB" else "rust",
        engine=engine,
        browserVersion=results.ENGINES[engine],
        checks=checks,
        **SERVED,
    )
    return browser, host


def raw(browser, host):
    return json.dumps(browser) + "\nDESTINATION " + json.dumps(host)


class Receipt(unittest.TestCase):
    def test_folder_counts_compare_bytes_and_unexpected_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "workspace"
            changed = original / "example"
            changed.mkdir(parents=True)
            self.assertFalse(any(storage(root, "stable").values()))
            for name, data in FILES.items():
                (original / name).write_bytes(data)
            self.assertEqual(storage(root, "stable")["originalExact"], 2)
            (original / "first.bin").rename(changed / "first.bin")
            (original / "second.bin").write_bytes(b"!" * len(FILES["second.bin"]))
            (changed / "extra.tmp").touch()
            self.assertEqual(
                storage(root, "stable"), dict(original=1, originalExact=0, changed=2, changedExact=1)
            )

    def test_distinguish_observer_and_business_verdicts(self):
        self.assertEqual(len(lab.FIRST), 12)
        for label in lab.PROFILES:
            with self.subTest(label):
                result = results.observation(label, 0, raw(*fake(label)), SERVED)
                expected = (
                    "stable-original"
                    if label.endswith("stable")
                    else (
                        "reselect" if label.endswith("visible") and label[0] in "BD" else "changed-directory"
                    )
                )
                self.assertEqual(result["result"], expected)
                self.assertNotIn("private text", json.dumps(result))
                self.assertNotIn("changed-directory", results.PASS)

    def test_no_directory_pass_inferred_from_http(self):
        browser, host = fake("D-chromium-desktop-late")
        page = browser["checks"][0]["scope"]
        for edit in (dict(changed=0, changedExact=0), dict(changedExact=0), dict(changed=2)):
            self.assertEqual(results.verdict("D", "late", page, host | edit), "storage-mismatch")
        self.assertEqual(
            results.verdict(
                "D", "late", page, host | dict(changed=0, changedExact=0, original=1, originalExact=1)
            ),
            "unconfirmed",
        )
        self.assertEqual(
            results.verdict(
                "D",
                "late",
                page | dict(exactReceipts=0, statuses=[409], successNotice=False),
                host | dict(changed=0, changedExact=0),
            ),
            "unconfirmed",
        )

    def test_late_requires_verified_prior_and_current_signal(self):
        browser, host = fake("B-chromium-desktop-late")
        page = browser["checks"][0]["scope"]
        for edit in (
            dict(held=0),
            dict(released=0),
            dict(sameScope=False),
            dict(movedCatalog=1),
            dict(sequence=["new", "post"], movedControl=1),
            dict(sequence=["post", "old"]),
            dict(sentSizes=[0]),
            dict(queuedEvents=True),
            dict(privateText="forbidden"),
        ):
            with self.assertRaises(ValueError):
                results.verdict("B", "late", page | dict(transport=page["transport"] | edit), host)
        for edit in (
            dict(previousReads=False),
            dict(currentReads=1),
            dict(verified=False),
            dict(resumes=0),
            dict(resumes=2),
            dict(starts=1),
            dict(answers=1),
            dict(steps=2),
            dict(group="D"),
            dict(case="visible"),
        ):
            with self.assertRaises(ValueError):
                results.verdict("B", "late", page, host | edit)

    def test_visible_requires_catalog_and_reselection(self):
        browser, host = fake("D-chromium-desktop-visible")
        page = browser["checks"][0]["scope"]
        self.assertEqual(
            results.verdict("D", "visible", page | dict(changedNotice=False), host), "unconfirmed"
        )
        for edit in (
            dict(visibleBefore=False),
            dict(catalogBefore=0),
            dict(statuses=[201]),
            dict(exactReceipts=False),
            dict(extra="private"),
        ):
            with self.assertRaises(ValueError):
                results.verdict("D", "visible", page | edit, host)

    def test_stable_two_files_need_exact_control_order(self):
        browser, host = fake("B-chromium-desktop-stable")
        page = browser["checks"][0]["scope"]
        page["transport"]["sequence"] = ["old", "old", "post", "post"]
        self.assertEqual(results.verdict("B", "stable", page, host), "unconfirmed")

    def test_wrong_source_or_missing_trace(self):
        label = "D-chromium-desktop-late"
        report, host = fake(label)
        for edit in (
            dict(backend="python"),
            dict(browserVersion="other"),
            dict(manifestSha256="0" * 64),
            dict(failed="failure"),
            dict(checks=report["checks"][:-1]),
            dict(boundary={"errors": 1}),
        ):
            with self.assertRaises(ValueError):
                results.observation(label, 0, raw(report | edit, host), SERVED)
        altered = deepcopy(report)
        altered["checks"][0]["check"] += "1"
        for text in (
            raw(altered, host),
            json.dumps(report),
            raw(report, host) + "\n" + raw(report, host),
            raw(*fake("D-chromium-touch-late")),
        ):
            with self.assertRaises(ValueError):
                results.observation(label, 0, text, SERVED)

    def test_failed_observer_keeps_counts_never_infers_success(self):
        label = "D-chromium-desktop-late"
        report, host = fake(label)
        report.update(kind="timeout", line=125, failed="private text")
        for text in (raw(report, host | dict(verified=False)), "", json.dumps(report)):
            row = results.observation(label, 1, text, SERVED)
            self.assertEqual(row["result"], "unobserved")
            self.assertNotIn("private text", json.dumps(row))

    def test_delayed_delivery_keeps_original_objects_once(self):
        code = (lab.HERE / "upload_destination_pair.mjs").read_text()
        gate = code[code.index("function observe(late)") : code.index("async function run(page")]
        for delayed in (True, False):
            js = (
                "const late = "
                + json.dumps(delayed)
                + "\n"
                + gate
                + """
import assert from 'node:assert/strict'
const window = {fetch: async (response) => response}
class WebSocket { set onmessage(callback) { this.handler = callback } }
class File { size = 7 }
class XMLHttpRequest { send(file) {return file} }
const scope = {base: 'target', selected: 'target/threads/one', target:'t', thread:'one', epoch:'e', arm:true}
const row = {id:'one', canSend:true, cwd:'/workspace', activeTurnId:null}
const response = (url, body) => ({url, ok:true, clone:() => ({ json: async () => body })})
const old = response(scope.selected+'/control',{targetId:'t',epoch:'e',thread:row})
const catalog = response('target/threads',{epoch:'e',threads:[{...row,cwd:'/workspace/example',title:'moved current'}]})
observe(late)
const gate = window.destinationGate
gate.begin(scope)
const tick = () => new Promise((r) => setImmediate(r))
const pending = window.fetch(old)
await tick()
assert.equal(gate.stats.held,1)
assert.equal(gate.stats.released,0)
const ws = new WebSocket()
const events = [], item = {}
ws.onmessage = function(data) {assert.equal(this,ws); events.push(data)}
ws.handler(item)
const newer = window.fetch(catalog)
await tick()
assert.equal(gate.stats.movedCatalog,Number(!late))
assert.equal(events.length,Number(!late))
gate.release()
assert.equal(await pending,old)
assert.equal(gate.stats.released,1)
const file = new File()
assert.equal(new XMLHttpRequest().send(file),file)
assert.deepEqual(gate.stats.sequence,['old','post'])
assert.deepEqual(gate.stats.sentSizes,[7])
gate.drain()
gate.drain()
assert.equal(await newer,catalog)
assert.equal(gate.stats.movedCatalog,1)
assert.equal(events.length,1)
assert.equal(events[0],item)
"""
            )
            subprocess.run(
                ["node", "--input-type=module", "-"],
                input=js,
                text=True,
                env={"PATH": "/usr/bin:/bin"},
                timeout=5,
                check=True,
            )

    def test_check_locations_in_driver(self):
        lines = (lab.HERE / "upload_destination_pair.mjs").read_text().splitlines()
        for step, line in results.CHECKS.items():
            if step.startswith("INT."):
                self.assertEqual(lines[line - 1].strip(), "check(")
                self.assertEqual(lines[line].strip(), f"'{step}',")

    def test_published_record_when_present(self):
        path = lab.PUBLIC / "upload-destination.json"
        if path.exists():
            data = json.loads(path.read_bytes())
            results.validate(data)
            for key in ("matrix", "pins", "freeze"):
                with self.assertRaises(ValueError):
                    results.validate(data | {key: None})
            wrong = deepcopy(data)
            wrong["attempts"][0][lab.FIRST[0]]["result"] = "reselect"
            with self.assertRaises(ValueError):
                results.validate(wrong)


if __name__ == "__main__":
    unittest.main()
