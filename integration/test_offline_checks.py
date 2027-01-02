"""Verify the two batch selectors and offline receipts without launching products."""

from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import offline_checks as lab
from batch import BE, ROOT, git


def encoded(row):
    return (json.dumps(row, sort_keys=True) + "\n").encode()


class FrozenInputs(unittest.TestCase):
    def test_only_the_two_complete_sets_of_commits(self):
        first, _ = lab.reviewed("001")
        current, _ = lab.reviewed("007")
        with self.assertRaises(ValueError):
            lab.reviewed("006")
        for branch in current:
            other = first[branch] if current[branch] != first[branch] else "0" * 40
            with (
                self.subTest(branch=branch),
                patch("batch.read_pins", return_value=current | {branch: other}),
                self.assertRaisesRegex(ValueError, "Mixed migration"),
            ):
                lab.reviewed("007")

    def test_both_helpers_and_probe_bodies_are_unchanged(self):
        for name in lab.PROBES_001:
            first = lab.driver_bytes("001", name)
            current = lab.driver_bytes("007", name)
            self.assertEqual(current, (ROOT / "integration" / name).read_bytes())
            # Exclude the module docstring and host-side setup. This covers the whole
            # isolated probe, its launcher, timeout and receipt filter.
            body = first.split(b"\n", 1)[1].split(b"\ndef run(matrix, output):")[0]
            self.assertIn(b"def isolated_run(", body)
            self.assertTrue(current.split(b"\n", 1)[1].startswith(body))
        with patch("batch.git", return_value=b"different"), self.assertRaisesRegex(ValueError, "probe"):
            lab.driver_bytes("001", "offline_checks.py")
        with self.assertRaises(ValueError):
            lab.driver_bytes("007", "unreviewed.py")
        self.assertEqual(len(lab.FIXTURES), 21)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for number in ("001", "007"):
                pins, _ = lab.reviewed(number)
                for name in lab.FIXTURES:
                    path = root / name
                    path.parent.mkdir(exist_ok=True)
                    branch = BE if name.startswith("scripts/") else "main"
                    path.write_bytes(git(ROOT, "show", f"{pins[branch]}:{name}"))
                lab.check_fixtures(root)
            (root / "scripts/test_rust_python_import.py").write_bytes(b"different")
            with self.assertRaisesRegex(ValueError, "fixtures"):
                lab.check_fixtures(root)

    def test_exact_assembly_program_and_group_receipts(self):
        for number in ("001", "007"):
            pins, published = lab.reviewed(number)
            folder = ROOT / "docs/acceptance" / number
            version = json.loads((folder / "versions.json").read_bytes())
            freeze = json.loads((folder / "freeze.json").read_bytes())
            source = version, published["sources"], freeze
            groups = published["groups"]

            def checked_group(matrix, src, g):
                self.assertEqual((matrix, src), (folder, source))
                return Path(g), groups[g]

            with (
                patch("evidence.context", return_value=source) as context,
                patch("evidence.checked_group", side_effect=checked_group) as checked,
                patch(
                    "scripts.build.common.digest", side_effect=lambda f: groups[f.parts[0]]["binarySha256"]
                ) as digest,
            ):
                for labels in ("CD", "ACD"):
                    programs, proofs = lab.builds(folder, pins, published, labels)
                    self.assertEqual(list(programs), list(labels))
                    self.assertEqual(
                        proofs,
                        {k: {s: groups[k][s] for s in ("run", "binarySha256")} for k in labels},
                    )
                for wrong in (
                    (dict(version, batch="other"), source[1], freeze),
                    (version, {}, freeze),
                    (version, source[1], dict(freeze, snapshot="other")),
                ):
                    context.return_value = wrong
                    with self.assertRaisesRegex(ValueError, "assembly"):
                        lab.builds(folder, pins, published, "ACD")
                context.return_value = source
                digest.side_effect = None
                digest.return_value = groups["D"]["binarySha256"]
                with self.assertRaisesRegex(ValueError, "build"):
                    lab.builds(folder, pins, published, "CD")
                digest.return_value = groups["C"]["binarySha256"]
                for field in ("run", "binarySha256", "frontendSha256"):
                    checked.side_effect = None
                    checked.return_value = Path("C"), groups["C"] | {field: "other"}
                    with self.subTest(field=field), self.assertRaisesRegex(ValueError, "build"):
                        lab.builds(folder, pins, published, "CD")


class Driver(unittest.TestCase):
    def test_both_migration_programs_receive_all_three_isolated_checks(self):
        reference = json.loads((ROOT / "docs/acceptance/001/migration-offline.json").read_bytes())
        for number in ("001", "007"):
            pins, matrix = lab.reviewed(number)
            folder = ROOT / "docs/acceptance" / number
            with self.subTest(number=number), TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
                output = Path(tmp).resolve()
                scratch = output / "lab"
                clone = lab.driver_bytes(number, "offline_checks.py")
                scratch.mkdir()
                (scratch / "offline_checks.py").write_bytes(clone)
                programs = {g: output / g for g in "CD"}
                for path in programs.values():
                    path.write_bytes(path.name.encode())
                proofs = {
                    g: dict(
                        run=matrix["groups"][g]["run"],
                        binarySha256=hashlib.sha256(p.read_bytes()).hexdigest(),
                    )
                    for g, p in programs.items()
                }
                metadata = dict(
                    programs=proofs,
                    batch=matrix["batch"],
                    source=pins["main"],
                    rust=pins[BE],
                    driver=hashlib.sha256(clone).hexdigest(),
                )
                replies = []
                for row in reference["results"]:
                    fields = {k: v for k, v in row.items() if k not in ("group", "exit", "passed", "log")}
                    replies.append(subprocess.CompletedProcess([], 0, encoded(fields), b""))
                with (
                    patch.object(lab, "prepare", return_value=(scratch, programs, metadata)) as prepare,
                    patch.object(lab.subprocess, "run", side_effect=replies) as runner,
                ):
                    self.assertEqual(lab.run(folder, output, number), 0)
                prepare.assert_called_once_with(folder, output, number, "offline_checks.py")
                self.assertEqual(runner.call_count, 6)
                for command, row in zip(runner.call_args_list, reference["results"], strict=True):
                    argv = command.args[0]
                    self.assertEqual(
                        argv[:4], ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
                    )
                    self.assertIn(programs[row["group"]], argv)
                    self.assertEqual(argv[-2:], ["--probe", row["case"]])
                    self.assertEqual(command.kwargs["timeout"], 120)
                report = json.loads((output / "report.json").read_bytes())
                self.assertEqual(report["results"], reference["results"])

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
    def test_exact_matrix_and_receipts(self):
        for number in ("001", "007"):
            with self.subTest(batch=number):
                self.compare_receipts(number)

    def compare_receipts(self, number):
        root = Path(__file__).resolve().parents[1]
        folder = root / "docs/acceptance" / number
        report = json.loads((folder / "migration-offline.json").read_text())
        pins, matrix = lab.reviewed(number)
        if number == "001":
            self.assertEqual(report["batch"], lab.BATCH)
        self.assertEqual(report["batch"], matrix["batch"])
        self.assertEqual(report["source"], pins["main"])
        self.assertEqual(report["rust"], pins["feature/rust-rc-backend"])
        driver = lab.driver_bytes(number, "offline_checks.py")
        self.assertEqual(report["driver"], hashlib.sha256(driver).hexdigest())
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
