"""Confirm upstream 023 waits retain first failures and do not borrow startup traffic."""

from hashlib import sha256
import json
import subprocess
import unittest

from batch import FE, ROOT, git, read_pins
import replay_trace
import waits_023 as driver
import waits_023_results as reader


def source(name, revision=None):
    revision = revision or read_pins(ROOT / "integration/batches/023.json")[FE]
    return git(ROOT, "show", revision + ":" + driver.script(name)).decode()


class ScopeTests(unittest.TestCase):
    def test_upstream_hold_and_first_error(self):
        helper = source("held_response")
        tests = source("test_fe12_pair_waits")
        self.assertEqual(
            sha256(tests.encode()).hexdigest(),
            "7fdfe19ed6efffddc4d7541fa37d4cc09528d8819bd80a735f5375cb555e2e20",
        )
        # Run the two actual, pure JS controls. No frontend installation or live browser.
        checks = tests[tests.index("test('INT-092") : tests.index("test('W18-471")]
        self.assertEqual(checks.count("test('INT-092/093"), 2)
        program = "import assert from 'node:assert/strict'\nimport test from 'node:test'\n" + helper + checks
        result = subprocess.run(
            ["node", "--unhandled-rejections=strict", "--input-type=module", "--test-reporter=tap"],
            input=program,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        self.assertEqual(result.stderr, "")
        self.assertIn("# pass 2", result.stdout)

    def test_login_click_failure_precedes_session_teardown(self):
        # The browser control fails before navigation. Separately invoke the actual
        # login function with a synthetic click failure and no browser or network.
        for mode in ("before", "after"):
            code = driver.fixture(source("registry_fixture"), "registry_fixture", mode)
            login = code[code.index("async function login(") : code.index("async function pair(")]
            helper = source("held_response") if mode == "after" else ""
            control = """
                import assert from 'node:assert/strict'
                const auth = '/synthetic/', button = () => ({})
                let stage, armed = false
                const click = new Error('synthetic click')
                const read = Promise.withResolvers()
                const page = {
                  locator: () => ({fill: async () => {}}),
                  waitForResponse(path) {
                    assert.equal(path, auth + 'session')
                    armed = true
                    return read.promise
                  }
                }
                await assert.rejects(
                  login(page, 'example', '', async () => { assert.ok(armed); throw click }),
                  error => error === click && stage === 'login',
                )
                read.reject(new Error('synthetic closed session wait'))
                await new Promise(resolve => setImmediate(resolve))
                console.log('reported')
            """
            result = subprocess.run(
                ["node", "--unhandled-rejections=strict", "--input-type=module"],
                input=helper + login + control,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if mode == "before":
                self.assertEqual(result.returncode, 1)
                self.assertIn("Error: synthetic closed session wait", result.stderr)
                self.assertEqual(result.stdout, "")
            else:
                self.assertEqual((result.returncode, result.stderr, result.stdout), (0, "", "reported\n"))

    def test_only_navigation_changed(self):
        for name, line in [("interaction_pair", 122), ("fe11_selection_pair", 49)]:
            current = source(name)
            self.assertEqual(driver.fixture(current, name, "normal"), current)
            for mode, expected in [("after", current), ("before", source(name, driver.PREVIOUS))]:
                with self.subTest(mode=mode, name=name):
                    changed = driver.fixture(current, name, mode)
                    self.assertEqual(changed.splitlines()[line - 1].strip(), driver.INJECT)
                    self.assertEqual(changed.replace(driver.INJECT, driver.NAVIGATE), expected)
                    self.assertEqual("heldResponse(" in changed, mode == "after")

    def test_registry_is_local_to_input(self):
        name = "registry_fixture"
        current = source(name)
        self.assertNotIn(driver.registry("normal"), replay_trace.REVIEWED)
        self.assertEqual(driver.registry("before"), replay_trace.REGISTRY_019)
        for mode in driver.MODES:
            variant = driver.fixture(current, name, mode)
            self.assertEqual(sha256(variant.encode()).hexdigest(), driver.registry(mode))
            self.assertEqual("heldResponse(" in variant, mode != "before")
            with self.assertRaises(ValueError):
                driver.fixture(current + " ", name, mode)
        with self.assertRaises(ValueError):
            driver.fixture(current, name, "mixed")


class EvidenceTests(unittest.TestCase):
    def test_published_controls_separate_from_positive_inputs(self):
        folder = ROOT / "docs/acceptance/023/waits"
        matrix = json.loads((folder.parent / "matrix.json").read_bytes())
        runs = json.loads((folder / "runs.json").read_bytes())
        rows = list(map(json.loads, (folder / "paired.jsonl").read_bytes().splitlines()))
        details = json.loads((folder / "diagnostics.json").read_bytes())
        self.assertEqual(matrix["batch"], driver.BATCH)
        self.assertEqual(runs["batch"], driver.BATCH)
        self.assertEqual(runs["pins"], read_pins(ROOT / "integration/batches/023.json"))
        self.assertEqual(set(runs["groups"]), {"B", "D"})
        for group, proof in runs["groups"].items():
            self.assertEqual(proof, {k: matrix["groups"][group][k] for k in reader.replay_evidence.PROOF})
        self.assertEqual(set(runs["attempts"]), set(reader.SLOTS))
        self.assertEqual(len({r["attempt"] for r in rows}), 6)
        self.assertEqual(len(rows), 12)
        for key in reader.SLOTS:
            group, mode = key.split("-")
            attempt = runs["attempts"][key]
            seen = [r for r in rows if r["attempt"] == attempt["attempt"]]
            self.assertEqual([r["case"] for r in seen], list(reader.CASES))
            self.assertEqual(attempt["state"], "finished" if mode == "normal" else "failed")
            for row, info in zip(seen, details["diagnostics"][key], strict=True):
                self.assertEqual(row["group"], group)
                self.assertEqual(info["input"], f"{group}-{row['case']}-chromium-touch")
                reader.verdict(key, row)
                if mode == "normal":
                    self.assertEqual(reader.login_events(replay_trace.check(info["login"])), info["login"])
                else:
                    self.assertEqual(info["events"], [])

    def test_touch_label_is_not_proof_of_a_second_device(self):
        touch = dict(id="FE3.account.scope", input="touch", viewport={"width": 390, "height": 844})
        desktop = dict(id="FE3.account.scope", input="mouse", viewport={"width": 1360, "height": 840})
        reader.report_fields("normal", json.dumps({"checks": [touch, desktop]}))
        for mode, raw in [
            ("normal", json.dumps({"checks": [desktop, desktop]})),
            ("after", '{"kind":"timeout"}'),
            ("before", "{}"),
        ]:
            with self.assertRaises(ValueError):
                reader.report_fields(mode, raw)

    def test_early_session_and_subsequent_reload_do_not_replace_login_read(self):
        events = []
        for page in (1, 2):
            for api in ("H027", "H020", "H027", "H045", "H027", "H045"):
                key = len(events) + 1
                events.extend([[key, page, "request", key, api], [key, page, "response", key, 200]])
        login = reader.login_events(events)
        self.assertEqual(login, events[2:8] + events[14:20])
        for changed in (
            events[:12],
            events[:4] + events[6:],
            events[:6] + [[5, 1, "failed", 5]] + events[6:],
            events[:19] + [[19, 2, "response", 19, 403]] + events[20:],
        ):
            with self.assertRaises(ValueError):
                reader.login_events(changed)

    def test_cannot_hide_failure(self):
        row = dict(
            group="B",
            case="clients",
            view="touch",
            state="failed",
            checks=[],
            errors={},
            nodeExit=1,
            exit=1,
            clues=[],
            failure="start",
            nodeOutput=True,
            events=0,
            line=122,
        )
        reader.verdict("B-after", row)
        for wrong in (dict(line=49), dict(exit=0), dict(events=1), dict(state="passed")):
            with self.assertRaises(ValueError):
                reader.verdict("B-after", row | wrong)
        for label in ("B-before", "B-normal"):
            with self.assertRaises(ValueError):
                reader.verdict(label, row)
