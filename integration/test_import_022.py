"""022. Reject selector drift, masked failures and mixed build receipts without contacting a service."""

from hashlib import sha256
from pathlib import Path
import unittest

from batch import ROOT, BE, git
from decision_service_results import load
import import_022 as probe
import import_022_diagnose as inspect
import import_022_results as report
from scripts.build.common import digest


class Fixtures(unittest.TestCase):
    def test_legacy_only_inserts_the_manual_browser(self):
        pins, ids = probe.reviewed(probe.original.IDENTITY)
        self.assertEqual(len(ids), 114)
        source = git(ROOT, "show", pins[BE] + ":" + probe.FILE)
        adapted = probe.DRIVER(source)
        self.assertEqual(adapted.count(probe.legacy.READBACK), 1)
        self.assertEqual(
            adapted.split("async def revalidate(")[1], source.decode().split("async def revalidate(")[1]
        )
        with self.assertRaises(ValueError):
            probe.DRIVER(source + b"\n")
        self.assertIn("assert.equal(first,statusReads[1])", probe.browser.first_read())
        self.assertIn("assert.equal(statusReads.length,2)", probe.browser.first_read())
        self.assertIn("assert.equal(reconnect,1)", probe.browser.first_read())

    def test_diagnostic_adds_only_counters(self):
        pins, _ = probe.reviewed(["import_recovery"])
        source = git(ROOT, "show", pins[BE] + ":" + probe.FILE)
        text = inspect.observe(source)
        for marker, extra in inspect.TRACES:
            self.assertIn(extra + marker, text)
            text = text.replace(extra + marker, marker)
        self.assertEqual(text.replace(inspect.STATUS, ""), source.decode())
        for bad in ("IMPORT status 1 0 1 0 0 0", "IMPORT checkpoint 0 99", "IMPORT unsupported 2"):
            with self.assertRaises(ValueError):
                report.observations(bad)

    def test_service_isolation_and_completion(self):
        self.assertEqual(len(set(probe.CASES)), len(probe.CASES))
        for case in probe.CASES:
            self.assertEqual(probe.register(case).count('"--case"'), 1)
            proof = "PASS import recovery " + case + "\n"
            self.assertEqual(report.verify_markers(proof, case, 0), [case])
            for text, code in ((proof, 1), ("", 0), (proof + proof, 0), ("PASS import recovery legacy", 0)):
                with self.assertRaises(ValueError):
                    report.verify_markers(text, case, code)
        with self.assertRaises(ValueError):
            probe.register("legacy")

    def test_diagnostic_scopes(self):
        pins, _ = probe.reviewed(["import_recovery"])
        raw = git(ROOT, "show", pins[BE] + ":" + probe.FILE)
        for case, module, adapt, _ in report.CONTRASTS.values():
            self.assertIn(case, probe.NEW)
            code = adapt(raw)
            compile(code, probe.FILE, "exec")
            self.assertIn("await asyncio.sleep(3.4)", code)
            if module is report.window:
                self.assertEqual(code.replace(module.TRACE, module.WAIT), inspect.observe(raw))
                self.assertTrue(module.TRACE.endswith("raise"))
            if adapt is report.triggers.login:
                body = code.split("async def revalidate(")[1].split("async def restart_extended(")[0]
                self.assertNotIn("await workspace(", body)
                self.assertIn("an incomplete operation or pending checkpoint", body)
                self.assertIn("publicRead", code)
            if adapt is report.triggers.stop:
                self.assertIn("await disconnect(owner, base, host, ready)", code)
                self.assertIn('checkpoint(state, case != "cleared_check")\n            case = "stop"', code)
        with self.assertRaises(ValueError):
            report.failure("TimeoutError")
        for wrong in ([], [["startup", 0]], [["checkpoint", 1, 1], ["startup", 0], ["stopped", 0, 0]]):
            with self.assertRaises(ValueError):
                report.verify_sequence(wrong, "pending_check", "login", "revalidate")


class Archive(unittest.TestCase):
    def test_reproductions_and_controls(self):
        data = load(ROOT / "docs/acceptance/022/import.json")
        rows = data["rows"]
        (interrupted,) = data["interrupted"]
        self.assertIs(interrupted["launched"], False)
        first = {r["case"]: r for r in rows if not r["diagnostic"]}
        self.assertEqual(
            [k for k, r in first.items() if r["exit"]],
            ["stale_operation", "missing_operation", "pending_check", "changed_account", "temporary_check"],
        )
        probes = {r["case"]: r for r in rows if r["diagnostic"]}
        self.assertEqual(interrupted["fixture"], probes["stale_operation"]["service"]["fixture"])
        self.assertEqual([r["contrast"] for r in data["contrasts"]], list(report.CONTRASTS))
        self.assertEqual(len({r["attempt"] for r in rows + data["contrasts"]}), 19)
        for case, row in probes.items():
            self.assertEqual(row["exit"], 1)
            failure = row["service"]["failure"]["point"]
            self.assertEqual(failure, first[case]["service"]["failure"]["point"])
            events = row["service"]["events"]
            report.verify_sequence(events, case, True, failure)
            if case == "temporary_check":
                self.assertEqual(failure, "restartWorkspace")
                self.assertIn(["afterSaved", 1, 3, 3], events)
            elif case == "pending_check":
                self.assertEqual(events[-1], ["status", 0, 1, 0, 1, 1, 0, 1, 1])
            else:
                self.assertEqual(events[-1], ["status", 1, 0, 0, 1, 0, 0, 0, 0])
        for extra in data["contrasts"]:
            name = extra["contrast"]
            case, module, _, _ = report.CONTRASTS[name]
            self.assertEqual(extra["case"], case)
            self.assertEqual(extra["first"], first[case]["attempt"])
            self.assertEqual(extra["prior"], probes[case]["attempt"])
            self.assertEqual(extra["entry"], digest(Path(module.__file__)))
            for k in ["web", "binary", "run", "selector", "group"]:
                self.assertEqual(extra[k], first[case][k])
            result = extra["service"]
            events = result["events"]
            report.verify_sequence(events, case, name, result.get("failure", {}).get("point"))
            self.assertEqual(extra["exit"], int(name != "stop"))
            if name == "login":
                self.assertIn(["publicRead", 0, 0], events)
                self.assertEqual(events[-1], probes[case]["service"]["events"][-1])
            elif name == "stop":
                self.assertEqual(result["cases"], ["stop"])
                self.assertEqual(events[-1], ["stopped", 0, 0])
            else:
                self.assertEqual(events[-2:], [["window", 4, 4, 1, 3, 3], ["timeout", 1, 0, 1, 0, 0]])

    def test_verified_sources(self):
        out = ROOT / "docs/acceptance/022"
        matrix = load(out / "matrix.json")
        data = load(out / "import.json")
        self.assertEqual(data["pins"], probe.reviewed(probe.original.IDENTITY)[0])
        self.assertEqual(data["batch"], matrix["batch"])
        self.assertEqual(data["entry"], digest(Path(probe.__file__)))
        self.assertEqual(data["diagnostic"], digest(Path(inspect.__file__)))
        self.assertEqual(data["contract"], probe.original.CURRENT)
        self.assertEqual(data["originalFixture"], probe.VERIFY)
        rows = data["rows"]
        self.assertEqual(len(set(r["attempt"] for r in rows)), len(rows))
        initial = {r["case"]: r for r in rows if not r["diagnostic"]}
        self.assertEqual(list(initial), ["upgrade", "import", *probe.CASES])
        self.assertEqual(len(initial), sum(not r["diagnostic"] for r in rows))
        repeats = [r for r in rows if r["diagnostic"]]
        self.assertEqual([r["case"] for r in repeats], [c for c in probe.NEW if initial[c]["exit"]])
        for row in rows:
            group = row["group"]
            self.assertEqual(group, "B" if row["case"] == "upgrade" else "D")
            ref = matrix["groups"][group]
            self.assertEqual(
                (row["binary"], row["web"], row["run"]),
                (ref["binarySha256"], ref["frontendSha256"], ref["run"]),
            )
            if row["case"] in ("upgrade", "import"):
                fields = dict(
                    row,
                    batch=data["batch"],
                    browser=row["selector"],
                    pair=group,
                    accepted=True,
                    fixture=probe.VERIFY,
                )
                report.verify_ui(fields, group, ref)
                for invalid in (
                    dict(batch="021"),
                    dict(observation=row["observation"] | dict(reconnect=2)),
                    dict(observation=row["observation"] | dict(fallback=1)),
                    dict(browser=sha256(probe.original.import_browser().encode()).hexdigest()),
                ):
                    with self.assertRaises(ValueError):
                        report.verify_ui(fields | invalid, group, ref)
                continue
            result = row["service"]
            self.assertEqual(result["exit"], row["exit"])
            self.assertEqual(row["selector"], sha256(probe.register(row["case"]).encode()).hexdigest())
            if row["diagnostic"]:
                self.assertEqual(initial[row["case"]]["attempt"], row["first"])
                self.assertTrue(result["events"])
            else:
                self.assertEqual(result["fixture"], probe.VERIFY)
            if row["exit"]:
                self.assertEqual(result["cases"], [])
                self.assertEqual(result["statuses"], [])
                self.assertNotIn("capture", result)
                self.assertIn("failure", result)
            else:
                self.assertEqual(result["cases"], [row["case"]])
                self.assertEqual(result["samples"], len(result["statuses"]))
