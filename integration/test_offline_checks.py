"""Verify the 001 offline receipt policy and command selection without launching products."""

import hashlib
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import offline_checks as lab


def encoded(row):
    return (json.dumps(row, sort_keys=True) + "\n").encode()


class Driver(unittest.TestCase):
    def test_exact_refusals_and_commands(self):
        source, destination = Path("input"), Path("target")
        with patch("offline_checks.subprocess.run") as run:
            for message, reason in lab.REASONS.items():
                run.return_value = subprocess.CompletedProcess([], 1, b"", message + b"\n")
                if reason == "not-installed":
                    result = lab.refuse(source)
                    expected = [lab.PROGRAM, "--data-dir", source, "--check"]
                else:
                    result = lab.refuse(source, destination)
                    expected = [
                        lab.PROGRAM,
                        "prepare-upgrade",
                        "--data-dir",
                        source,
                        "--restore-dir",
                        destination,
                    ]
                self.assertEqual(run.call_args.args[0], expected)
                self.assertEqual(result, dict(refusalExit=1, reason=reason, stdoutBytes=0))

    def test_other_failures_do_not_count_as_refusal(self):
        with patch("offline_checks.subprocess.run") as run:
            reason = b"Error: First setup requires an interactive terminal"
            for code, out, err, dest in (
                (1, b"", reason, "destination"),
                (1, b"", b"Error: Offline upgrade failed SQLite validation", None),
                (1, b"", b"Error: Missing config", None),
                (1, b"{}", reason, None),
                (0, b"", reason, None),
                (2, b"", reason, None),
            ):
                run.return_value = subprocess.CompletedProcess([], code, out, err)
                with self.assertRaises(ValueError):
                    lab.refuse("source", dest)

    def test_receipt_does_not_accept_mixed_versions_extras_or_missing_control(self):
        valid = dict(
            case="check24",
            sourceSchema=24,
            originalUnchanged=True,
            refusalExit=1,
            stdoutBytes=0,
            controlAuthorization="isolated",
            controlSchema=25,
            reason="not-installed",
            copyUnchanged=True,
        )
        self.assertEqual(lab.receipt("check24", encoded(valid)), valid)
        for field, value in (
            ("case", "check25"),
            ("sourceSchema", 25),
            ("controlAuthorization", "released"),
            ("controlSchema", 24),
            ("copyUnchanged", 1),
            ("originalUnchanged", False),
            ("stdoutBytes", False),
            ("reason", "integrity"),
            ("detail", "unknown"),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                lab.receipt("check24", encoded(valid | {field: value}))
        for value in (b"", b"[]", encoded(valid) * 2, b'{"case": "check24", ' + encoded(valid)[1:]):
            with self.assertRaises(ValueError):
                lab.receipt("check24", value)

    def test_preparation_needs_both_backups_and_no_published_destination(self):
        valid = dict(
            case="prepare24",
            sourceSchema=24,
            originalUnchanged=True,
            refusalExit=1,
            stdoutBytes=0,
            controlAuthorization="isolated",
            controlSchema=25,
            reason="sqlite",
            existingFilesUnchanged=True,
            targetPublished=False,
            backupSchema=24,
            controlBackupSchema=24,
        )
        self.assertEqual(lab.receipt("prepare24", encoded(valid)), valid)
        for field, value in (
            ("targetPublished", True),
            ("existingFilesUnchanged", False),
            ("backupSchema", 25),
            ("controlBackupSchema", None),
            ("reason", "not-installed"),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                lab.receipt("prepare24", encoded(valid | {field: value}))


class Published(unittest.TestCase):
    def test_exact_001_matrix_and_receipts(self):
        root = Path(__file__).resolve().parents[1]
        folder = root / "docs/acceptance/001"
        report = json.loads((folder / "migration-offline.json").read_text())
        matrix = json.loads((folder / "matrix.json").read_text())
        pins = json.loads((root / "integration/batches/001.json").read_text())
        self.assertEqual(report["batch"], lab.BATCH)
        self.assertEqual(report["batch"], matrix["batch"])
        self.assertEqual(report["source"], pins["main"])
        self.assertEqual(report["rust"], pins["feature/rust-rc-backend"])
        self.assertEqual(report["driver"], hashlib.sha256(Path(lab.__file__).read_bytes()).hexdigest())
        self.assertEqual(
            report["programs"],
            {g: {k: matrix["groups"][g][k] for k in ("binarySha256", "run")} for g in "CD"},
        )
        self.assertEqual(
            [(r["group"], r["case"]) for r in report["results"]],
            [(g, case) for g in "CD" for case in ("check24", "check25", "prepare24")],
        )
        for row in report["results"]:
            row.pop("group")
            self.assertIs(row.pop("passed"), True)
            self.assertEqual(row.pop("exit"), 0)
            log = row.pop("log")
            self.assertEqual(log, hashlib.sha256(encoded(row)).hexdigest())
            self.assertEqual(lab.receipt(row["case"], encoded(row)), row)


if __name__ == "__main__":
    unittest.main()
