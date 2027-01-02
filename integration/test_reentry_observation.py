"""Offline only. Exercise the pinned source and local counters, never the service or browser."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from batch import FE, ROOT, git, read_pins
import current_goals
import reentry_observation as obs


class ObservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        commit = read_pins(ROOT / "integration/batches/007.json")[FE]
        cls.files = {
            name: git(ROOT, "show", f"{commit}:scripts/frontend_acceptance/{name}")
            for name in current_goals.COMMON | current_goals.LIMITS
        }

    def seed(self, work, *_args):
        src = work / "src"
        parent = src / "scripts/frontend_acceptance"
        parent.mkdir(parents=True)
        for name, data in self.files.items():
            (parent / name).write_bytes(data)
        return src, None

    def test_archived_diagnostics_are_separate_from_the_first_pass(self):
        folder = ROOT / "docs/acceptance/007"
        proof = json.loads((folder / "matrix.json").read_bytes())
        for phase in ("preview", "details"):
            details = phase == "details"
            record = json.loads((folder / f"reentry-observe-{phase}.json").read_bytes())
            self.assertEqual(record["tools"], obs.tools())
            self.assertEqual(record["matrixSha256"], obs.MATRIX_007)
            self.assertEqual(record["kind"], "independent-diagnostic")
            self.assertEqual(record["batch"], proof["batch"])
            self.assertEqual(record["phase"], phase)
            self.assertEqual(set(record["groups"]), set("ABCD"))
            for group, result in record["groups"].items():
                for key in ("run", "frontendSha256", "binarySha256", "frontendFiles"):
                    self.assertEqual(result[key], proof["groups"][group][key])
                with TemporaryDirectory() as tmp:
                    src, _ = self.seed(Path(tmp))
                    self.assertEqual(obs.baseline.install(src, group, details=details), result["fixtures"])
                    script = src / "scripts/frontend_acceptance/goal_limits_pair.mjs"
                    script.write_text(
                        obs.instrument(script.read_text(), group, obs.DETAIL if details else obs.SCENARIO)
                    )
                    self.assertEqual(obs.digest(script), result["measuredScript"])
                *controls, last = result["cases"]
                self.assertEqual(
                    [r["case"] for r in controls],
                    ["clients"] if details else ["clients", obs.baseline.CONTROL],
                )
                self.assertTrue(all(c["passed"] and c["exit"] == 0 for c in controls))
                self.assertEqual(last["passed"], group in "AB" or (group == "D" and details))
                if last["passed"]:
                    obs.baseline.decode(last["checks"], group, last["native"], details=details)
                    self.assertEqual(last["observed"]["value"], "absent" if details else "proposal")
                    self.assertNotIn("failureState", last)
                    continue
                state = obs.validate(last["failureState"])
                self.assertTrue(state["selected"]["online"] and state["selected"]["ok"])
                self.assertFalse(state["selected"]["manageable"])
                self.assertEqual(state["intents"], 0)
                self.assertEqual(state["emergency"], group == "D")
                if group == "C":
                    self.assertTrue(state["waitingPermission"])
                    self.assertEqual(state["recent"]["targets"], 3)
                    self.assertFalse(state["selected"]["lastInWindow"])
                    self.assertFalse(state["ui"]["dialog"]["visible"] or state["ui"]["warningAnywhere"])
                else:
                    self.assertTrue(state["rejection"])
                    self.assertNotIn("ui", state)

    def test_pinned_preview_and_details_preserve_all_original_lines(self):
        self.assertTrue(obs.TOOLS.items() <= obs.tools().items())
        for group in "ABCD":
            for name in (obs.SCENARIO, obs.DETAIL):
                with self.subTest(group=group, name=name), TemporaryDirectory() as tmp:
                    src, _ = self.seed(Path(tmp))
                    obs.baseline.install(src, group, details=name == obs.DETAIL)
                    raw = (src / "scripts/frontend_acceptance/goal_limits_pair.mjs").read_text()
                    text = obs.instrument(raw, group, name)
                    lines = text.removesuffix(obs.SAMPLE).splitlines()
                    for before, after in zip(raw.splitlines(), lines, strict=True):
                        self.assertIn(before, after)
                    self.assertIn("await exact(view, permission).waitFor()", lines[151])
                    for op in ("waitFor(", "setTimeout(", "page.route(", ".fetch(", ".click(", "check("):
                        self.assertEqual(raw.count(op), text.count(op))
                    if shutil.which("node"):
                        subprocess.run(
                            ["node", "--check", "--input-type=module"], input=text.encode(), check=True
                        )
                    other = obs.SCENARIO if name == obs.DETAIL else obs.DETAIL
                    for args in (
                        (raw + "\n", group, name),
                        (raw, group, other),
                        (raw, "A" if group in "CD" else "D", name),
                    ):
                        with self.assertRaises(ValueError):
                            obs.instrument(*args)

    @unittest.skipUnless(shutil.which("node"), "Node required to exercise the JavaScript counters")
    def test_failure_counts_omit_raw_material_and_freeze_the_selected_reply(self):
        # Execute only the new counter functions. No upstream code, disk, requests or browser.
        source = (
            obs.SAMPLE.replace(
                "import { writeFileSync } from 'node:fs'",
                """
const records = []
function writeFileSync(_, text) { records.push(JSON.parse(text)) }
""",
            )
            + """
const api='base/', scope={path:'session',base:'local',id:'first'}
const reply = url => ({url:()=>url, ok:()=>true, headers:()=>({})})
const selected = reply(api+'targets')
const reads = [reply('session/details?section=plan'),reply('session/details?section=goal'),
               selected,reply('session/control'),reply('local/operations?threadId=first')]
const ids=[]
const getComputedStyle = () => ({visibility:'visible'})
const draft='hidden-value'
const input={value:draft,getClientRects:()=>[1],matches:()=>false,getAttribute:()=>null}
const empty = { count:()=>0 }
function loc(nodes) { return {evaluateAll:(fn,arg)=>fn(nodes,arg),locator:()=>empty} }
const exact=()=>empty
const page={locator:()=>empty,evaluate:()=>true}
const ui={page,view:loc([input]),input:loc([input]),start:loc([]),pause:loc([]),draft,permission:'secret'}
let watch={ui,offset:2,selected:{response:selected,target:{manageable:false,connectionState:'online'},
            expected:false},denials:()=>1,permission:true,returned:true}
await failed()
await failed()
emergency(true,true)
reads.push(reply(api+'targets'))
watch={offset:2,ui,selected:{response:selected,target:{manageable:true,connectionState:'online'},
       expected:false},denials:()=>0}
await failed()
watch={offset:2,ui}
emergency(true,true)
watch={}
emergency(false,false)
process.stdout.write(JSON.stringify(records))
"""
        )
        raw = subprocess.check_output(["node", "--input-type=module"], input=source.encode())
        for private in (b"hidden-value", b"secret", b"session/", b"base/"):
            self.assertNotIn(private, raw)
        timeout, denied, fatal, early = map(obs.validate, json.loads(raw))
        self.assertTrue(timeout["waitingPermission"] and timeout["directoryReturned"])
        self.assertEqual((timeout["denied"], timeout["intents"]), (1, 0))
        self.assertTrue(timeout["selected"]["hasFlag"] and timeout["selected"]["lastInWindow"])
        self.assertFalse(timeout["selected"]["manageable"])
        self.assertEqual(
            [timeout["recent"][k] for k in ("targets", "controls", "operations", "goals")], [1, 1, 1, 0]
        )
        self.assertEqual((timeout["all"]["plans"], timeout["all"]["goals"]), (1, 1))
        self.assertEqual(timeout["ui"]["editor"], {"count": 1, "visible": 1, "enabled": 1})
        self.assertEqual((timeout["ui"]["matching"], timeout["ui"]["warning"]), (1, 0))
        self.assertTrue(denied["selected"]["manageable"] and not denied["selected"]["expectedManageable"])
        self.assertFalse(denied["selected"]["lastInWindow"])
        self.assertEqual((denied["denied"], denied["recent"]["targets"]), (0, 2))
        self.assertTrue(fatal["emergency"] and fatal["uncaught"] and fatal["rejection"])
        self.assertNotIn("ui", fatal)
        self.assertFalse(early["entered"] or early["routed"])
        for invalid in (
            timeout | {"denied": True},
            timeout | {"raw": "value"},
            timeout | {"waitingHidden": True},
            timeout | {"selected": timeout["selected"] | {"text": "raw"}},
            timeout | {"recent": timeout["recent"] | {"total": 1000}},
            timeout | {"ui": timeout["ui"] | {"matching": "draft"}},
            timeout | {"ui": timeout["ui"] | {"dialog": {"count": 0, "visible": 1, "enabled": 0}}},
        ):
            with self.assertRaises(ValueError):
                obs.validate(invalid)

    def test_absent_report_is_not_a_negative_observation(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            stage = work / obs.SCENARIO
            stage.mkdir()
            row = dict(case=obs.SCENARIO, passed=False)
            (work / (obs.SCENARIO + ".out")).touch()
            self.assertEqual(obs.diagnostic(row, work), row | dict(measured=False, stdoutPresent=False))
            self.assertEqual(obs.diagnostic(row | {"passed": True}, work), row | {"passed": True})
            (stage / "reentry-counts.json").write_text('{"private":"text"}')
            for passed in (False, True):
                with self.assertRaises(ValueError):
                    obs.diagnostic(row | {"passed": passed}, work)

    def test_controls_are_untouched_and_failure_of_clients_stops_the_probe(self):
        for details, lead, expected in (
            (False, False, ["clients"]),
            (False, True, ["clients", obs.baseline.CONTROL, obs.SCENARIO]),
            (True, True, ["clients", obs.DETAIL]),
        ):
            with self.subTest(details=details, lead=lead), TemporaryDirectory() as tmp:
                work = Path(tmp)
                target = work / "target"
                (target / "backend").mkdir(parents=True)
                binary = target / "backend/codex-rc"
                binary.touch()
                proof = dict(
                    run="fake", frontendSha256="test", binarySha256=obs.digest(binary), frontendFiles=7
                )

                def probe(src, _browser, _target, _work, _group, case, count):
                    script = (src / "scripts/frontend_acceptance/goal_limits_pair.mjs").read_text()
                    self.assertEqual(obs.SAMPLE in script, case in (obs.SCENARIO, obs.DETAIL))
                    self.assertEqual(count, 7)
                    return dict(case=case, passed=lead, exit=int(not lead))

                with (
                    patch.object(obs.paired, "checked_group", return_value=(target, proof)),
                    patch.object(obs.paired, "prepare", side_effect=self.seed),
                    patch.object(obs.paired, "manifest", return_value={"sha256": "test"}),
                    patch.object(obs.baseline, "probe", side_effect=probe),
                    redirect_stdout(StringIO()),
                ):
                    result = obs.run_group(None, ({},), None, work, "C", details, {"groups": {"C": proof}})
                self.assertEqual([r["case"] for r in result["cases"]], expected)
                self.assertEqual(list(work.iterdir()), [target])


if __name__ == "__main__":
    unittest.main()
