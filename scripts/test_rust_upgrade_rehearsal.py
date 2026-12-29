"""Compare simulated Rust command routing with real isolated Python CLI recoveries.

Use unittest for the simulation and Python control. The standard offline runner
can also pass a packaged Rust binary as the first positional argument.
"""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import rust_upgrade_rehearsal as upgrade
from codex_rc.config_file import configuration_environment
from codex_rc.offline_upgrade import prepare_upgrade
from codex_rc.recovery import inspect_restore, reconcile
from codex_rc.server.backup import backup_state, stage_restore, verify_backup
from codex_rc.server.repository import StateRepository


def encoded(report):
    return (json.dumps(report, separators=(",", ":")) + "\n").encode()


def clean():
    return dict(authorization="isolated", conflicts=[], changes={k: 0 for k in upgrade.COUNTERS})


class Reports(unittest.TestCase):
    def test_only_complete_zero_change_isolated_previews(self):
        upgrade.authorization(clean())
        for field in upgrade.COUNTERS:
            for value in (1, -1, True, False, 0.0, None, "0"):
                report = clean()
                report["changes"][field] = value
                with self.subTest(field=field, value=value), self.assertRaises(upgrade.Rejected):
                    upgrade.authorization(report)
        for change in (
            {"authorization": "released"},
            {"authorization": "unknown"},
            {"conflicts": ["operation_schema"]},
            {"conflicts": None},
            {"changes": {}},
            {"changes": clean()["changes"] | {"unrecognized": 0}},
            {"user": "fixture"},
        ):
            with self.subTest(change=change), self.assertRaises(upgrade.Rejected):
                upgrade.authorization(clean() | change)

    def test_preparation_report_names_versions_and_exact_types(self):
        report = clean() | dict(sourceSchema=24, schema=25, personalCopied=True, backup="central-123")

        def check(raw):
            return upgrade.prepared(raw, 24, 25, True)

        self.assertEqual(check(encoded(report)), "central-123")
        for change in (
            {"sourceSchema": 23},
            {"sourceSchema": 24.0},
            {"schema": 24},
            {"personalCopied": 1},
            {"personalCopied": False},
            {"backup": "../central-123"},
            {"backup": "central-x/../central-123"},
            {"backup": "/central-123"},
            {"backup": ""},
            {"backup": None},
            {"configuration": "fixture"},
        ):
            with self.subTest(change=change), self.assertRaises(upgrade.Rejected):
                check(encoded(report | change))
        for malformed in (
            json.dumps(report).encode(),
            b'{"schema":25,' + encoded(report)[1:],
            encoded(report) + b"{}\n",
            b'{"value":NaN}',
        ):
            with self.assertRaises(ValueError):
                check(malformed)


class SimulatedCommands(upgrade.Rehearsal):
    """Mock only the Rust CLI wire. Compute the backup and DB effects using Python."""

    def __init__(self, root, version, *, personal=False):
        self.calls = []
        super().__init__(root, version, replacement=Path("/never-executed"), personal=personal)

    def invoke(self, action, *args, old=False, reject=False):
        self.calls.append((action, args, old, reject))
        if action == "--package-info":
            return encoded({"schemaVersion": 25})
        if action == "backup":
            if not old or args != ("--data-dir", self.source):
                raise AssertionError("backup requires previous program and source")
            return f"Private backup verified: {backup_state(self.source).name}\n".encode()
        if old:
            raise AssertionError("candidate operation sent to predecessor")
        if action == "verify-backup":
            if args != ("--backup-dir", args[1]):
                raise AssertionError("verify-backup syntax")
            version = verify_backup(args[1], self.source / upgrade.RECOVERY)
            return encoded(dict(format=1, schema=version, restoreVerified=True))
        if action == "inspect-restore" and args == ("--restore-dir", self.staged):
            return encoded(inspect_restore(self.staged))
        with configuration_environment(None, data_dir=self.source):
            if action == "stage-restore":
                dry = args[-1] == "--dry-run"
                expected = ("--upgrade-schema", "--backup-dir", args[2], "--restore-dir", self.staged)
                if args != expected + (("--dry-run",) if dry else ()):
                    raise AssertionError("stage-restore syntax")
                with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                    staged = Path(tmp) / "dry" if dry else self.staged
                    stage_restore(args[2], staged, upgrade_schema=True)
                    return encoded(
                        dict(
                            format=1,
                            restoreVerified=True,
                            sourceSchema=self.version,
                            schema=25,
                            dryRun=dry,
                            personalCopied=False,
                            **inspect_restore(staged),
                        )
                    )
            if action == "prepare-upgrade" and args == self.paths:
                try:
                    report = prepare_upgrade(self.staged)
                except ValueError:
                    if reject:
                        return None
                    raise
                if reject:
                    raise AssertionError("existing staged directory overwritten")
                return encoded(report)
            if action == "reconcile-restore" and args in (self.paths, (*self.paths, "--apply")):
                return encoded(reconcile(self.staged, self.source / upgrade.DB, apply=args[-1] == "--apply"))
        raise AssertionError("unexpected command or path")


class Isolated(unittest.TestCase):
    def work(self):
        temporary = tempfile.TemporaryDirectory(dir=upgrade.scratch())
        self.addCleanup(temporary.cleanup)
        return Path(temporary.name)


class SimulatedRouting(Isolated):
    def test_exact_routes_use_release_only_after_isolated_preview(self):
        for version in upgrade.VERSIONS:
            with self.subTest(version=version):
                case = SimulatedCommands(self.work(), version)
                result = case.run()
                calls = [row[0] for row in case.calls]
                self.assertEqual(upgrade.original(case.source), case.before)
                if version == 25:
                    self.assertEqual(calls, ["--package-info"])
                    self.assertFalse(case.staged.exists())
                    continue
                self.assertEqual(calls[:4], ["--package-info", "backup", "verify-backup", "stage-restore"])
                self.assertEqual(case.calls[3][1][-1], "--dry-run")
                if version == 24:
                    self.assertEqual(
                        calls[4:8], ["prepare-upgrade", "verify-backup", "inspect-restore", "prepare-upgrade"]
                    )
                    self.assertTrue(case.calls[7][3])
                    self.assertEqual(len(case.archives), 2)
                    self.assertFalse(result["personalCopied"])
                else:
                    self.assertEqual(calls[4:6], ["stage-restore", "inspect-restore"])
                    self.assertNotIn("--dry-run", case.calls[4][1])
                    self.assertNotIn("prepare-upgrade", calls)
                    self.assertEqual(len(case.archives), 1)
                self.assertEqual(calls[-3:], ["reconcile-restore", "reconcile-restore", "inspect-restore"])
                self.assertEqual(case.calls[-3][1], case.paths)
                self.assertEqual(case.calls[-2][1], (*case.paths, "--apply"))
                self.assertEqual(inspect_restore(case.staged), {"authorization": "released"})
                for name in upgrade.TLS:
                    self.assertFalse((case.staged / name).samefile(case.source / name))

    def test_missing_wrong_type_and_downgrade_fail_before_backup(self):
        for value in (None, False, 24.0, "25", 23, 26):
            case = SimulatedCommands(self.work(), 24)
            with patch.object(case, "invoke", return_value=encoded(dict(schemaVersion=value))) as invoke:
                with self.assertRaises(upgrade.Rejected):
                    case.run()
                invoke.assert_called_once_with("--package-info")
                self.assertFalse((case.source / "backups").exists())

    def test_preview_conflict_changes_or_unexpected_release_never_apply(self):
        for change in (
            {"conflicts": ["history"]},
            {"authorization": "released"},
            {"changes": clean()["changes"] | {"removedGrants": 1}},
        ):
            case = SimulatedCommands(self.work(), 23)
            original = case.invoke

            def faulty(action, *args, **kwargs):
                if action == "reconcile-restore":
                    self.assertNotIn("--apply", args)
                    return encoded(clean() | change)
                return original(action, *args, **kwargs)

            with patch.object(case, "invoke", side_effect=faulty), self.assertRaises(upgrade.Rejected):
                case.run()
            self.assertEqual(inspect_restore(case.staged)["authorization"], "isolated")
            self.assertEqual(upgrade.original(case.source), case.before)

    def test_false_release_or_preemptive_apply_caught_by_sqlite_checkpoint(self):
        for premature in (False, True):
            case = SimulatedCommands(self.work(), 22)
            original = case.invoke

            def faulty(action, *args, **kwargs):
                if action == "reconcile-restore":
                    if premature:
                        self.assertNotIn("--apply", args)
                        reconcile(case.staged, case.source / upgrade.DB, apply=True)
                        return encoded(clean())
                    if "--apply" in args:
                        return encoded(clean() | {"authorization": "released"})
                return original(action, *args, **kwargs)

            with patch.object(case, "invoke", side_effect=faulty), self.assertRaises(upgrade.Rejected):
                case.run()
            self.assertFalse((case.staged / "tls.key").exists())

    def test_rollback_manifest_reuse_damage_or_deleted_file_blocks_apply(self):
        for fault in ("reuse", "copy", "digest", "missing", "symlink"):
            case = SimulatedCommands(self.work(), 24, personal=True)
            original = case.invoke

            def corrupt(action, *args, **kwargs):
                result = original(action, *args, **kwargs)
                if action == "prepare-upgrade" and not kwargs.get("reject"):
                    report = json.loads(result)
                    path = case.source / "backups" / report["backup"] / upgrade.MANIFEST
                    if fault == "reuse":
                        return encoded(report | {"backup": next(iter(case.archives))})
                    if fault == "copy":
                        previous = case.source / "backups" / next(iter(case.archives))
                        for file in previous.iterdir():
                            (path.parent / file.name).write_bytes(file.read_bytes())
                        return result
                    if fault == "digest":
                        data = json.loads(path.read_bytes())
                        data["files"][upgrade.DB] = "f" * 64
                        path.write_bytes(encoded(data))
                    else:
                        path.unlink()
                        if fault == "symlink":
                            path.symlink_to(case.source / upgrade.DB)
                return result

            with self.subTest(fault=fault), patch.object(case, "invoke", side_effect=corrupt):
                with self.assertRaises((ValueError, OSError)):
                    case.run()
                self.assertEqual(inspect_restore(case.staged)["authorization"], "isolated")

    def test_published_dry_run_and_original_mutation_cannot_pass(self):
        for fault in ("dry", "source", "personal", "authorization"):
            case = SimulatedCommands(self.work(), 24, personal=True)
            original = case.invoke

            def alter(action, *args, **kwargs):
                raw = original(action, *args, **kwargs)
                if action == "stage-restore" and fault == "dry":
                    case.staged.mkdir(mode=0o700)
                if action == "prepare-upgrade" and fault == "personal":
                    (case.staged / upgrade.PERSONAL).unlink()
                if action == "reconcile-restore" and fault == "source" and "--apply" in args:
                    with closing(sqlite3.connect(case.source / upgrade.DB)) as db:
                        db.execute("DELETE FROM web_sessions")
                        db.commit()
                if action == "reconcile-restore" and fault == "authorization" and "--apply" in args:
                    with closing(sqlite3.connect(case.staged / upgrade.DB)) as db:
                        db.execute("UPDATE users SET username='other-fixture'")
                        db.commit()
                return raw

            with self.subTest(fault=fault), patch.object(case, "invoke", side_effect=alter):
                with self.assertRaises((ValueError, OSError)):
                    case.run()
                self.assertFalse((case.staged / "tls.crt").exists())


class PythonControl(Isolated):
    def test_same_schema_executes_only_the_package_query(self):
        work = self.work()
        binary = work / "simulated-candidate"
        binary.write_text("""#!/bin/sh
set -eu
echo "$@" >> "$(dirname "$0")/calls"
[ "$#" = 1 ] && [ "$1" = --package-info ] || exit 1
echo '{"schemaVersion":25}'
""")
        binary.chmod(0o700)
        receipt = upgrade.matrix(replacement=binary, previous=binary, versions=[25])
        self.assertEqual((work / "calls").read_text().splitlines(), ["--package-info"])
        self.assertEqual(receipt["cases"][0]["route"], "same")
        self.assertEqual(receipt["candidateSha256"], upgrade.digest(binary))

    def test_real_cli_all_schemas_on_disposable_databases(self):
        work = self.work()
        env = os.environ.copy()
        for key in ("TMPDIR", "TMP", "TEMP", "HOME", "SQLITE_TMPDIR", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
            env[key] = str(work)
        result = subprocess.run(
            [sys.executable, "-B", "-W", "error", upgrade.__file__, "--python-reference"],
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=300,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(result.stderr)
        self.assertNotIn(os.fsencode(work), result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(report["candidate"], "python-reference")
        self.assertIsNone(report["candidateSha256"])
        self.assertEqual([row["sourceSchema"] for row in report["cases"]], list(upgrade.VERSIONS))
        for row in report["cases"]:
            version = row["sourceSchema"]
            self.assertTrue(row["sourceUnchanged"])
            self.assertEqual(row["schema"], 25)
            if version == 25:
                self.assertEqual((row["route"], row["backups"]), ("same", 0))
                self.assertNotIn("authorization", row)
            else:
                self.assertEqual(row["route"], "prepare-upgrade" if version == 24 else "stage-restore")
                self.assertEqual(row["backups"], 2 if version == 24 else 1)
                self.assertIs(row["personalCopied"], version == 24)
                self.assertEqual((row["preview"], row["authorization"]), ("isolated", "released"))
        self.assertEqual(list(work.iterdir()), [])

    def test_real_disabled_account_with_grant_refuses_preparation_without_success_json(self):
        case = upgrade.Rehearsal(self.work(), 24, replacement=None)
        repo = StateRepository(case.source / upgrade.DB)
        member = repo.create_user("fixture-member", "synthetic-hash")
        repo.add_placeholder(member["id"], "Fixture")
        with repo.db(write=True) as db:
            db.execute("UPDATE users SET enabled=0 WHERE id=?", (member["id"],))
        before = upgrade.original(case.source)
        case.invoke("prepare-upgrade", *case.paths, reject=True)
        self.assertFalse(os.path.lexists(case.staged))
        self.assertEqual(before, upgrade.original(case.source))
        (image,) = (case.source / "backups").iterdir()
        upgrade.archive(case.source, image.name, 24)
        staged = case.root / "read-only-review"
        with configuration_environment(None, data_dir=case.source):
            stage_restore(image, staged, upgrade_schema=True)
        review = reconcile(staged, case.source / upgrade.DB, apply=False)
        self.assertEqual(review, clean() | {"changes": clean()["changes"] | {"removedGrants": 1}})
        self.assertEqual(inspect_restore(staged), {"authorization": "isolated"})

    def test_simulated_conflict_blocks_real_publication(self):
        case = upgrade.Rehearsal(self.work(), 24, replacement=None)
        with configuration_environment(None, data_dir=case.source):
            for change in (
                {"authorization": "released"},
                {"conflicts": ["target_recovery"]},
                {"changes": clean()["changes"] | {"removedGrants": 1}},
            ):
                with patch("codex_rc.offline_upgrade.reconcile", return_value=clean() | change) as preview:
                    with self.assertRaisesRegex(ValueError, "manual review"):
                        prepare_upgrade(case.staged)
                    self.assertIs(preview.call_args.kwargs["apply"], False)
                self.assertFalse(os.path.lexists(case.staged))
                self.assertEqual(upgrade.original(case.source), case.before)

    def test_failed_candidate_does_not_fall_back_or_print_a_success_report(self):
        work = self.work()
        binary = work / "fixture"
        binary.write_text("#!/bin/sh\nprintf 'private-fixture' >&2\nexit 1\n")
        binary.chmod(0o700)
        result = subprocess.run(
            [sys.executable, "-B", upgrade.__file__, "--replacement", binary], capture_output=True, timeout=60
        )
        self.assertEqual(result.returncode, 1)
        self.assertFalse(result.stdout)
        self.assertNotIn(b"private-fixture", result.stderr)
        self.assertNotIn(os.fsencode(work), result.stderr)


if __name__ == "__main__":
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        parser = argparse.ArgumentParser(allow_abbrev=False)
        parser.add_argument("binary", type=Path)
        parser.add_argument("--dist", type=Path, help="Accepted for the offline Rust verification runner")
        upgrade.main(["--replacement", str(parser.parse_args().binary.absolute())])
    else:
        unittest.main()
