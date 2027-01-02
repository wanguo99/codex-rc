"""Offline checks only. Exercise a simulated rejection without Playwright or a service."""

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
import reentry_rejection as lab


class RejectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        commit = read_pins(ROOT / "integration/batches/007.json")[FE]
        cls.files = {
            name: git(ROOT, "show", f"{commit}:scripts/frontend_acceptance/{name}")
            for name in current_goals.COMMON | current_goals.LIMITS
        }

    def prepare(self, work, *_args):
        src = work / "src"
        parent = src / "scripts/frontend_acceptance"
        parent.mkdir(parents=True)
        for name, data in self.files.items():
            (parent / name).write_bytes(data)
        return src, None

    def test_preserved_rejection_is_local_to_the_instrumented_attempt(self):
        folder = ROOT / "docs/acceptance/007"
        observed = json.loads((folder / "reentry-rejection.json").read_bytes())
        matrix = json.loads((folder / "matrix.json").read_bytes())
        self.assertEqual(observed["matrixSha256"], lab.obs.MATRIX_007)
        self.assertEqual(observed["batch"], matrix["batch"])
        self.assertEqual(observed["kind"], "independent-rejection")
        self.assertEqual(observed["tools"], lab.drivers())
        self.assertEqual(set(observed["groups"]), {"D"})
        result = observed["groups"]["D"]
        for key in ("run", "frontendSha256", "binarySha256", "frontendFiles"):
            self.assertEqual(result[key], matrix["groups"]["D"][key])
        with TemporaryDirectory() as tmp:
            src, _ = self.prepare(Path(tmp))
            self.assertEqual(lab.install(src, "D", details=False), result["fixtures"])
            script = src / "scripts/frontend_acceptance" / lab.MAIN
            self.assertEqual(lab.instrument(script, lab.SCENARIO), result["measuredScript"])
        clients, control, item = result["cases"]
        self.assertTrue(clients["passed"] and control["passed"])
        self.assertFalse(item["passed"])
        self.assertEqual(item["case"], lab.SCENARIO)
        self.assertEqual(item["failure"], "unverified")
        rejected = lab.validate(item["rejection"], lab.SCENARIO)
        self.assertEqual((rejected["script"], rejected["line"]), (lab.MAIN, 110))
        self.assertTrue(rejected["routeFulfill"] and rejected["alreadyHandled"])

    def test_fixed_lines_and_original_controls(self):
        self.assertEqual(lab.drivers()["reentry_observation.py"], lab.OBS_SHA)
        for case in (lab.SCENARIO, lab.DETAIL):
            with TemporaryDirectory() as tmp:
                src, _ = self.prepare(Path(tmp))
                lab.install(src, "D", details=case == lab.DETAIL)
                script = src / "scripts/frontend_acceptance" / lab.MAIN
                raw = script.read_text()
                other = lab.DETAIL if case == lab.SCENARIO else lab.SCENARIO
                with self.assertRaises(ValueError):
                    lab.instrument(script, other)
                lab.instrument(script, case)
                text = script.read_text()
                self.assertEqual(text.removesuffix(lab.sample(case)).replace(lab.MONITOR, ""), raw)
                self.assertIn("await route.fetch(", text.splitlines()[102])
                self.assertIn("await route.fulfill(", text.splitlines()[109])
                for op in ("waitFor(", ".route(", ".fetch(", ".click(", "check(", "setTimeout("):
                    self.assertEqual(raw.count(op), text.count(op))
                if shutil.which("node"):
                    subprocess.run(["node", "--check", script], check=True)
                with self.assertRaises(ValueError):
                    lab.instrument(script, case)

    def test_pilots_intact_and_monitor_only_on_reentry(self):
        for details, lead, expected in (
            (False, False, ["clients"]),
            (False, True, ["clients", lab.CONTROL, lab.SCENARIO]),
            (True, True, ["clients", lab.DETAIL]),
        ):
            with self.subTest(details=details, lead=lead), TemporaryDirectory() as tmp:
                work = Path(tmp)
                target = work / "target"
                (target / "backend").mkdir(parents=True)
                binary = target / "backend/codex-rc"
                binary.touch()
                proof = dict(
                    run="fake", frontendSha256="web", binarySha256=lab.digest(binary), frontendFiles=3
                )

                def probe(src, _browser, _target, _work, group, name, count):
                    self.assertEqual((group, count), ("D", 3))
                    text = (src / "scripts/frontend_acceptance" / lab.MAIN).read_text()
                    self.assertEqual(lab.MONITOR in text, name in (lab.SCENARIO, lab.DETAIL))
                    return dict(case=name, passed=lead, exit=int(not lead))

                with (
                    patch.object(lab.paired, "checked_group", return_value=(target, proof)),
                    patch.object(lab.paired, "prepare", side_effect=self.prepare),
                    patch.object(lab.paired, "manifest", return_value={"sha256": "web"}),
                    patch.object(lab, "probe", side_effect=probe),
                    redirect_stdout(StringIO()),
                ):
                    result = lab.observe(None, ({},), None, work, {"groups": {"D": proof}}, details)
                self.assertEqual([r["case"] for r in result["cases"]], expected)
                self.assertEqual(list(work.iterdir()), [target])

    @unittest.skipUnless(shutil.which("node"), "Node required to test the monitor")
    def test_fatal_rejection_still_exits_and_no_text_is_kept(self):
        # No real upstream code is executed. Throw in line 2 of the dummy module.
        with TemporaryDirectory() as tmp:
            script = Path(tmp) / lab.MAIN
            sample = lab.sample(lab.SCENARIO).replace(
                "import { writeFileSync } from 'node:fs'",
                "function writeFileSync(_, text) { process.stdout.write(text) }",
            )
            script.write_text(
                lab.MONITOR
                + "\nPromise.reject(new Error('route.fetch: private-value ECONNRESET'))\n"
                + sample
            )
            result = subprocess.run(
                ["node", "--unhandled-rejections=throw", script],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            self.assertEqual(result.returncode, 1)
            self.assertNotIn(b"private-value", result.stdout)
            self.assertNotIn(tmp.encode(), result.stdout)
            data = lab.validate(json.loads(result.stdout), lab.SCENARIO)
            self.assertEqual((data["script"], data["line"], data["type"]), (lab.MAIN, 2, "Error"))
            self.assertTrue(data["routeFetch"] and data["connectionError"])
            self.assertFalse(data["closed"] or data["routeFulfill"])

    @unittest.skipUnless(shutil.which("node"), "Node required to test the classifier")
    def test_whitelisted_locations_and_no_stack_or_multiline_message(self):
        source = (
            lab.sample(lab.SCENARIO)
            + r"""
const url = new URL('goal_limits_pair.mjs', import.meta.url)
const path = fileURLToPath(new URL('task_fixture_pair.mjs', import.meta.url))
const message = 'route.fulfill: Target page, context or browser has been closed\n    at deny ('+url+':103:1)'
const first = {name:'private-name', message, stack:'Error: '+message+'\n    at deny (' + url + ':110:11)'}
const second = {name:'TimeoutError', message:'hidden', stack:'TimeoutError: hidden\n    at async '+path+':22:10'}
const wrong = {name:'SyntaxError',message:'Unexpected token in JSON',stack:'SyntaxError: Unexpected token in JSON\n    at deny (/another/goal_limits_pair.mjs:103:8)'}
const out = {name:'Error',message:'raw',stack:'Error: raw\n    at async '+url+':272:8'}
process.stdout.write(JSON.stringify([first,second,wrong,out,null].map(inspectRejection)))
"""
        )
        raw = subprocess.check_output(["node", "--input-type=module"], input=source.encode())
        for item in (
            b"private-name",
            b"hidden",
            b"raw",
            b"file://",
            b"at deny",
            b"/another",
            b"Unexpected token",
        ):
            self.assertNotIn(item, raw)
        first, second, wrong, out, empty = (lab.validate(row, lab.SCENARIO) for row in json.loads(raw))
        self.assertEqual((first["script"], first["line"], first["type"]), (lab.MAIN, 110, "other"))
        self.assertTrue(first["closed"] and first["routeFulfill"])
        self.assertTrue(second["timeout"])
        self.assertEqual((second["script"], second["line"]), ("task_fixture_pair.mjs", 22))
        self.assertTrue(wrong["invalidJson"])
        for obj in (wrong, out, empty):
            self.assertIsNone(obj["script"])
            self.assertIsNone(obj["line"])

    def test_reject_raw_or_contradictory_data(self):
        data = dict.fromkeys(lab.FLAGS, False) | dict(type="Error", script=lab.MAIN, line=103)
        self.assertEqual(lab.validate(data, lab.SCENARIO), data)
        for changes in (
            {"script": "path/" + lab.MAIN},
            {"script": None},
            {"line": None},
            {"line": True},
            {"line": 272},
            {"type": "private-name"},
            {"message": "hidden"},
            {"stack": "raw"},
            {"closed": 1},
        ):
            with self.assertRaises(ValueError):
                lab.validate(data | changes, lab.SCENARIO)
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            folder = work / lab.SCENARIO
            folder.mkdir()
            row = dict(case=lab.SCENARIO, passed=False)
            self.assertEqual(lab.diagnostic(row, work), row)
            (folder / "rejection.json").write_text(json.dumps(data))
            self.assertEqual(lab.diagnostic(row, work), row | {"rejection": data})
            with self.assertRaises(ValueError):
                lab.diagnostic(row | {"passed": True}, work)


if __name__ == "__main__":
    unittest.main()
