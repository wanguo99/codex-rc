"""022 evidence cannot fill the partial 023 matrix. Verify fresh passes, controls and rejection."""

import ast
from collections import Counter
from hashlib import sha256
from pathlib import Path
import unittest

from batch import BE, ROOT, git
from decision_service_results import load
import import_023 as probe
import import_023_controls as controls
import import_023_results as report
from scripts.build.common import digest


def checks(text):
    return Counter(
        ast.dump(node)
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "check"
    )


class Inputs(unittest.TestCase):
    def test_new_sources(self):
        pins, ids = probe.reviewed()
        self.assertEqual(len(ids), 114)
        self.assertEqual(probe.INVENTORY, pins["main"])
        self.assertEqual(set(probe.CASES), {*probe.previous.CASES, "missing_revision"})
        for case in probe.CASES:
            self.assertEqual(probe.REGISTER(case).count('"--case"'), 1)
        with self.assertRaises(ValueError):
            probe.REGISTER("other")
        source = git(ROOT, "show", pins[BE] + ":" + probe.FILE)
        self.assertIn(b'"one earlier enrollment"', source)
        self.assertIn(b'"four new attempts"', source)
        self.assertIn(b'NO_TRANSFER = ("changed_account", "missing_revision")', source)
        for mode, (case, adapt) in controls.CONTROLS.items():
            self.assertIn(case, probe.CASES)
            script = adapt(source)
            compile(script, probe.FILE, "exec")
            prior = report.origin(mode, sha256(script.encode()).hexdigest())
            if mode in ("exhausted", "spare"):
                self.assertEqual(prior["fixtureCommit"], controls.HISTORICAL)
                with self.assertRaises(ValueError):
                    report.origin(mode, probe.VERIFY)
                with self.assertRaises(ValueError):
                    adapt(source + b"\n")
            else:
                self.assertEqual(prior, {})
                self.assertFalse(checks(source) - checks(script))
        login = controls.trigger.login(source).split("async def revalidate(")[1]
        self.assertNotIn("await workspace(", login.split("async def restart_extended(")[0])

    def test_require_matching_case_and_http_results(self):
        label = "missing_revision"
        log = "PASS import recovery " + label
        samples = [[k, "rust", "checked", 200] for k in ["H020", "H027", "H079"]]
        samples.append(["H075", "rust", "checked", 202])
        self.assertEqual(report.verify_case(log, label, label, 0, samples)["cases"], [label])
        for transcript, status, codes in [
            ("", 0, samples),
            (log + "\n" + log, 0, samples),
            (log, 1, samples),
            (log, 0, samples[:-1]),
            (log, 0, [samples[0], *samples[2:]]),
            (log.replace(label, "pending_check"), 0, samples),
            ("IMPORT unexpected 1\n" + log, 0, samples),
        ]:
            with self.assertRaises(ValueError):
                report.verify_case(transcript, label, label, status, codes)

    def test_negative_requires_original_failure_location_and_order(self):
        sequence = report.EXPECTED["exhausted"]
        markers = "\n".join("IMPORT " + " ".join(map(str, event)) for event in sequence)
        fail = '\nsecond = await settled(fresh, base, "online")\nin eventually\nTimeoutError'
        observed = report.verify_case(markers + fail, "exhausted", "temporary_check", 1, [])
        self.assertEqual(observed["failure"]["point"], "restartWorkspace")
        for text in (fail, markers + fail.replace("second", "first"), markers + "\n" + markers + fail):
            with self.assertRaises(ValueError):
                report.verify_case(text, "exhausted", "temporary_check", 1, [])


class Archive(unittest.TestCase):
    def test_023_evidence(self):
        matrix = load(report.PUBLIC)
        data = load(report.PUBLIC.with_name("import.json"))
        pins, _ = probe.reviewed()
        self.assertEqual(data["pins"], pins)
        self.assertEqual(data["batch"], matrix["batch"])
        self.assertEqual(data["matrix"], digest(report.PUBLIC))
        self.assertEqual(data["inventory"], pins["main"])
        self.assertEqual(data["contract"], probe.CONTRACT)
        self.assertEqual(data["fixture"], probe.VERIFY)
        self.assertEqual(data["verifier"], probe.VERIFIER)
        self.assertIs(data["partial"], True)
        self.assertEqual(data["group"], "D")
        d = matrix["groups"]["D"]
        self.assertEqual(
            (data["run"], data["binary"], data["web"]), (d["run"], d["binarySha256"], d["frontendSha256"])
        )
        rows = data["rows"]
        raw = git(ROOT, "show", pins[BE] + ":" + probe.FILE)
        modes = probe.STOCK | controls.CONTROLS
        self.assertEqual([r["mode"] for r in rows], list(modes))
        self.assertEqual(len({r["attempt"] for r in rows}), len(modes))
        stock = {}
        for row in rows:
            mode = row["mode"]
            case, adapt = modes[mode]
            self.assertEqual((row["case"], row["batch"], row["group"]), (case, probe.BATCH, "D"))
            self.assertEqual(row["selector"], sha256(probe.REGISTER(case).encode()).hexdigest())
            self.assertEqual(row["runner"], digest(Path(probe.__file__)))
            self.assertEqual(row["entry"], digest(Path(controls.__file__ if adapt else probe.__file__)))
            self.assertEqual(row["diagnostic"], bool(adapt))
            self.assertEqual(row["verifier"], probe.VERIFIER)
            self.assertEqual(row["fixture"], sha256(adapt(raw).encode() if adapt else raw).hexdigest())
            if adapt:
                self.assertEqual(row["stock"], stock[case])
                for k, v in report.origin(mode, row["fixture"]).items():
                    self.assertEqual(row[k], v)
            else:
                stock[case] = row["attempt"]
            detail = row["service"]
            self.assertEqual(detail["events"], report.EXPECTED.get(mode, []))
            self.assertEqual(row["exit"], detail["exit"])
            self.assertEqual(row["exit"], int(mode == "exhausted"))
            if mode == "exhausted":
                self.assertEqual(detail["statuses"], [])
                self.assertEqual(detail["cases"], [])
                self.assertNotIn("capture", detail)
                self.assertEqual(detail["failure"]["point"], "restartWorkspace")
                continue
            self.assertEqual(detail["samples"], len(detail["statuses"]))
            prefix = "MARGIN " if mode == "spare" else "IMPORT "
            log = [prefix + " ".join(map(str, e)) for e in detail["events"]]
            log.extend("PASS import recovery " + name for name in detail["cases"])
            report.verify_case("\n".join(log), mode, case, 0, detail["statuses"])
