"""Cross-check independent migration observations, including failed automatic restoration."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

import restore_triggers_lab as lab
from scripts.build.common import digest


def encoded(record):
    return b"OBSERVED " + json.dumps(record, sort_keys=True).encode() + b"\n"


def observation(case):
    return {
        "state": "online" if case != "missing" else "offline",
        "attempts": int(case == "new"),
        "initialized": int(case == "new"),
        "dials": int(case == "new"),
        "error": False,
        "statusReads": 4,
        "ok": case != "missing",
        "epoch": "none" if case == "missing" else case,
        "timedOut": case == "missing",
        "waitMs": 5001 if case == "missing" else 103,
    }


def example():
    count = dict(
        connection_attempts=1, target_grants=1, target_passwords=1, target_recovery=1, web_sessions=1
    )
    return dict(
        case="native",
        original=count,
        initial=count.copy(),
        middle=count | dict(connection_attempts=2, web_sessions=2),
        final=count | dict(connection_attempts=3, web_sessions=2),
        passed=True,
        stages=dict(
            H020=observation("new"),
            extraE00=dict(observation("same"), pong=True),
            restartE00=dict(observation("new"), pong=True),
        ),
    )


class Receipts(unittest.TestCase):
    def test_reject_partial_duplicated_or_private_results(self):
        row = example()
        raw = encoded(row)
        self.assertEqual(lab.parse("native", 0, raw), row)
        for bad in (
            b"",
            raw + raw,
            raw.replace(b'{"case":', b'{"case": "native", "case":'),
            encoded(dict(row, detail="unexpected")),
            encoded(dict(row, stages={"H020": row["stages"]["H020"]})),
            encoded(dict(row, initial=dict(row["initial"], target_grants=True))),
            encoded(dict(row, initial=dict(row["initial"], target_recovery=0))),
        ):
            with self.assertRaises(ValueError):
                lab.parse("native", 0, bad)
        for name, code in (("imported", 0), ("native", 1), ("native", 2)):
            with self.assertRaises(ValueError):
                lab.parse(name, code, raw)

    def test_no_false_pass_for_repeated_authentication_or_stale_generation(self):
        for stage, field, value in (
            ("extraE00", "attempts", 1),
            ("extraE00", "epoch", "new"),
            ("extraE00", "pong", False),
            ("restartE00", "epoch", "same"),
            ("restartE00", "dials", 0),
            ("H020", "timedOut", True),
            ("H020", "waitMs", True),
            ("H020", "error", True),
            ("H020", "attempts", 0),
            ("H020", "initialized", 0),
            ("H020", "extra", "unexpected"),
        ):
            row = example()
            row["stages"][stage][field] = value
            with self.subTest(stage=stage, field=field), self.assertRaises(ValueError):
                lab.parse("native", 0, encoded(row))

    def test_fresh_login_on_restart_cannot_prove_subscription_alone(self):
        row = example()
        del row["stages"]["restartE00"]
        row["stages"].update(reauthH020=observation("new"), reauthE00=dict(observation("same"), pong=True))
        with self.assertRaises(ValueError):
            lab.parse("native", 0, encoded(row))
        row["passed"] = False
        self.assertEqual(lab.parse("native", 1, encoded(row)), row)

    def test_keep_missed_connections_as_product_failures(self):
        row = example()
        before = dict(row["original"], target_recovery=0)
        row.update(
            case="imported",
            original=before,
            initial=dict(before, web_sessions=0),
            middle=before,
            final=before,
            passed=False,
        )
        for name in row["stages"]:
            row["stages"][name] = observation("missing")
            if name.endswith("E00"):
                row["stages"][name]["pong"] = True
        self.assertEqual(lab.parse("imported", 1, encoded(row)), row)
        bad = deepcopy(row)
        bad["passed"] = True
        with self.assertRaises(ValueError):
            lab.parse("imported", 0, encoded(bad))


class Published(unittest.TestCase):
    def test_verified_inputs_and_separate_controls(self):
        root = Path(__file__).resolve().parents[1]
        for batch, (name, ident, backend) in lab.INPUTS.items():
            directory = root / "docs/acceptance" / batch
            matrix = json.loads((directory / (name + ".json")).read_text())
            evidence = json.loads((directory / "restore-triggers.json").read_text())
            self.assertEqual(evidence["batch"], ident)
            self.assertEqual(evidence["batch"], matrix["batch"])
            self.assertEqual(evidence["rust"], backend)
            self.assertEqual(evidence["main"], lab.MAIN)
            self.assertEqual(evidence["helpers"], lab.REVIEWED)
            self.assertEqual(evidence["probe"], digest(root / "integration" / lab.PROBE))
            self.assertEqual(evidence["limitsMs"], dict(settle=5000, quiet=400, pong=6000))
            self.assertEqual(
                evidence["programs"],
                {
                    g: {k: matrix["groups"][g][k] for k in ("run", "binarySha256", "frontendSha256")}
                    for g in "CD"
                },
            )
            self.assertEqual(
                [(r["group"], r["case"]) for r in evidence["results"]],
                [(g, c) for g in "CD" for c in ("python", "native", "imported")],
            )
            for report in evidence["results"]:
                group, code, log = report.pop("group"), report.pop("exit"), report.pop("log")
                with self.subTest(batch=batch, group=group, case=report["case"]):
                    banner = b"PASS: 6 v2 HTTP operations validated against the reference route models\n"
                    self.assertEqual(log, sha256(banner + encoded(report)).hexdigest())
                    self.assertEqual(lab.parse(report["case"], code, encoded(report)), report)
                    self.assertEqual(set(report["stages"]), {"H020", "extraE00", "restartE00"})
                    imported = report["case"] == "imported"
                    self.assertIs(report["passed"], not imported)
                    self.assertEqual(
                        [report[t]["web_sessions"] for t in ("original", "initial", "middle", "final")],
                        [1, 0, 1, 1] if imported else [1, 1, 2, 2],
                    )
                    self.assertEqual(
                        [report[p]["connection_attempts"] for p in ("initial", "middle", "final")],
                        [1, 1, 1] if imported else [1, 2, 3],
                    )
                    for phase in ("original", "initial", "middle", "final"):
                        self.assertEqual(report[phase]["target_recovery"], int(report["case"] == "native"))
                    for name, step in report["stages"].items():
                        self.assertIs(step["ok"], not imported)
                        self.assertIs(step["error"], False)
                        self.assertIs(step["timedOut"], imported)
                        self.assertEqual(step["state"], "offline" if imported else "online")
                        self.assertEqual(
                            step["epoch"], "none" if imported else ("same" if name == "extraE00" else "new")
                        )
                        count = int(not imported and name != "extraE00")
                        for key in ("attempts", "dials", "initialized"):
                            self.assertEqual(step[key], count)
                        if imported:
                            self.assertGreaterEqual(step["waitMs"], 5000)


if __name__ == "__main__":
    unittest.main()
