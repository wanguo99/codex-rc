"""Cross-check independent migration observations, including failed automatic restoration."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import restore_triggers_lab as lab
from scripts.build.common import digest
from verify_matrix import compare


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


class Frozen007(unittest.TestCase):
    """Check 007 before any product run. These inputs contain no measured trigger results."""

    def setUp(self):
        directory = lab.ROOT / "docs/acceptance/007"
        self.pins = lab.read_pins(lab.ROOT / "integration/batches/007.json")
        self.version = json.loads((directory / "versions.json").read_bytes())
        self.freeze = json.loads((directory / "freeze.json").read_bytes())
        self.directory = directory
        # Model only the source boundary. Real build records must pass checked_group separately.
        self.source = (self.version, self.version["sources"], self.freeze)
        self.header = dict(
            **self.freeze,
            branches=self.version["branches"],
            framework=self.version["framework"],
            sources=self.source[1],
            groups=self.version["profiles"],
        )

    def test_fixed_inputs_and_unchanged_probe(self):
        self.assertEqual(lab.INPUTS["007"][0], "matrix")
        self.assertEqual(self.pins, lab.PINS_007)
        self.assertEqual(self.freeze, lab.FREEZE_007)
        self.assertEqual(digest(self.directory / "versions.json"), self.freeze["versions"])
        self.assertEqual(digest(lab.ROOT / "integration" / lab.PROBE), lab.PROBE_SHA)
        self.assertEqual(lab.CASES, ("python", "native", "imported"))
        lab.check_007(self.pins, self.source, self.header)
        matrix_path = self.directory / "matrix.json"
        if matrix_path.is_file():
            matrix = json.loads(matrix_path.read_bytes())
            lab.check_007(self.pins, (self.version, matrix["sources"], self.freeze), matrix)
            compare(matrix["groups"])
            self.assertEqual(set(matrix["sources"]), set(self.version["sources"]))
            for key, entry in self.version["sources"].items():
                for field in ("commit", "tree", "path"):
                    self.assertEqual(matrix["sources"][key][field], entry[field])
            for group, profile in self.version["profiles"].items():
                self.assertEqual(matrix["groups"][group]["profile"], profile)

    def test_reject_relabelled_builds_and_any_changed_branch(self):
        old = lab.ROOT / "docs/acceptance/006/increment.json"
        prior = json.loads(old.read_bytes())
        for branch in self.pins:
            with self.subTest(branch=branch), self.assertRaises(ValueError):
                lab.check_007(self.pins | {branch: "0" * 40}, self.source, self.header)
        for field in self.freeze:
            source = (self.version, self.source[1], self.freeze | {field: prior[field]})
            with self.subTest(freeze=field), self.assertRaises(ValueError):
                lab.check_007(self.pins, source, self.header)
        for field in ("batch", "versions", "snapshot", "branches", "sources", "framework", "groups"):
            with self.subTest(matrix=field), self.assertRaises(ValueError):
                lab.check_007(self.pins, self.source, self.header | {field: prior[field]})
        with self.assertRaises(ValueError):
            lab.check_007(self.pins, self.source, prior | self.freeze)
        with self.assertRaises(ValueError):
            lab.check_007(self.pins, self.source, self.header | {"kind": "incremental"})

    def test_refreshed_inputs_mandatory_before_any_probe(self):
        # Stop at the baseline receipt, without extracting files or starting a service.
        output = Path("unwritten")
        with (
            patch.object(lab, "read", return_value=self.header),
            patch.object(lab, "context", return_value=self.source),
            patch.object(Path, "mkdir"),
            patch.object(lab, "extract") as extract,
            patch.object(lab, "digest", return_value="changed") as check,
            patch.object(lab, "checked_group") as group,
            self.assertRaisesRegex(ValueError, "refreshed inventory"),
        ):
            lab.prepare("007", Path("synthetic"), output)
        extract.assert_called_with(lab.ROOT, self.pins[lab.BE], output / "lab", ("scripts", lab.REFRESH))
        check.assert_called_once_with(output / "lab" / lab.REFRESH)
        group.assert_not_called()


class Published(unittest.TestCase):
    def test_verified_inputs_and_separate_controls(self):
        root = Path(__file__).resolve().parents[1]
        # The two prior measured batches are mandatory. A freeze alone supplies no 007 observations.
        batches = ["001", "006"]
        if (root / "docs/acceptance/007/restore-triggers.json").exists():
            batches.append("007")
        for batch in batches:
            name, ident, backend = lab.INPUTS[batch]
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
