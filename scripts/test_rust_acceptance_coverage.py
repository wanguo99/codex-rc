"""Synthetic runner records only. No server, executable, browser or network is started."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import rust_acceptance_coverage as audit
import rust_matrix as matrix
from rust_baseline import (
    BACKEND,
    INITIAL,
    INITIAL_PROOF,
    LATEST,
    LEGACY,
    LEGACY_PRODUCT,
    MAIN,
    REFRESH,
    RULES,
)
from rust_regression import SUITES

PRIVATE = "private-fixture"
SIDES = ("rust", "python")


def write_json(path, value):
    path.write_text(json.dumps(value) + "\n")


def snapshot(root):
    return {
        p.relative_to(root): (audit.stamp(p), sha256(p.read_bytes()).digest() if p.is_file() else None)
        for p in root.rglob("*")
    }


class AcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = sorted(matrix.transports())
        created = {"H002", "H005", "H009", "H010", "H026", "H030", "H031", "H057", "H061", "H101"}
        accepted = {"H007", "H055", "H075"}
        codes = {**dict.fromkeys(created, 201), **dict.fromkeys(accepted, 202)}
        cls.pairs = [[key, side, "checked", codes.get(key, 200)] for key in cls.keys for side in SIDES]

    def setUp(self):
        parent = Path(os.environ["TMPDIR"]).resolve(strict=True)
        self.assertFalse(parent.is_relative_to("/tmp"))
        scratch = tempfile.TemporaryDirectory(dir=parent)
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.binary = self.root / PRIVATE
        self.binary.write_bytes(os.urandom(45))
        self.digest = sha256(self.binary.read_bytes()).hexdigest()
        self.build = dict(binarySha256=self.digest, frontendSha256="c" * 64, observerSha256="d" * 64)

    def capture(self, folder, name, rows):
        write_json(
            folder / f"{name}.json",
            dict(
                format=matrix.FORMAT,
                inventory=matrix.CATALOG,
                binarySha256=self.digest,
                script=f"test_rust_{name}.py",
                observations=rows,
            ),
        )

    def batch(self, names=SUITES, *, failures=None, label="original"):
        failures = failures or {}
        folder = self.root / label
        folder.mkdir(mode=0o700)
        record = self.root / f"{label}.txt"
        lines = [f"Candidate {self.digest}"]
        for index, name in enumerate(reversed(names), 1):
            code = failures.get(name, 0)
            lines.append(f"{index}/{len(names)} {name} exit={code} seconds=1.0")
            log = folder / f"{name}.log"
            if code:
                log.write_text(f"Traceback (most recent call last):\nAssertionError: {PRIVATE}\n")
                continue
            rows = []
            if name == "v2_contract":
                n = len(self.keys)
                rows = [[key, side, "rejected", 401] for key in self.keys for side in SIDES]
                write_json(
                    log,
                    {
                        side: dict(
                            registered=n, missing=[], placeholders=[], anonymous={"401": n}, validationFirst=0
                        )
                        for side in SIDES
                    },
                )
            elif name == "transfer":
                log.write_text("F24-112 isolated Rust transfer passed (explicit same-OS rehearsal)\n")
            elif name == "upgrade_rehearsal":
                migrations = []
                for version, route, count in [
                    (24, "prepare-upgrade", 2),
                    (23, "stage-restore", 1),
                    (22, "stage-restore", 1),
                    (21, "stage-restore", 1),
                ]:
                    migrations.append(
                        dict(
                            sourceSchema=version,
                            schema=25,
                            sourceUnchanged=True,
                            route=route,
                            backups=count,
                            personalCopied=version == 24,
                            preview="isolated",
                            authorization="released",
                        )
                    )
                same = dict(sourceSchema=25, schema=25, sourceUnchanged=True, route="same", backups=0)
                write_json(
                    log,
                    dict(
                        candidate="replacement",
                        backupProvider="python-reference",
                        candidateSha256=self.digest,
                        previousSha256=None,
                        cases=[same, *migrations],
                    ),
                )
            elif name == "soak":
                write_json(
                    log,
                    dict(
                        complete=True,
                        build=self.build,
                        kind="short",
                        durationSeconds=18,
                        elapsedSeconds=18.25,
                    ),
                )
            elif name == "platform_package":
                write_json(
                    log,
                    dict(
                        build=self.build,
                        checks=["synthetic"],
                        executableBytes=self.binary.stat().st_size,
                        assetChecks=3,
                    ),
                )
            else:
                if name == "auth":
                    rows = self.pairs
                log.write_text(f"https://example.invalid/{PRIVATE}\nPASS: synthetic fixture\n")
            self.capture(folder, name, rows)
        if failures:
            lines.append("Failed suites: " + " ".join(sorted(failures)))
        record.write_text("\n".join(lines) + "\n")
        return folder, record

    def check_cli(self, expected, folder, record=None, *retries):
        args = [str(folder), "--binary", str(self.binary)]
        if record:
            args.extend(["--transcript", str(record)])
        for directory, transcript in retries:
            args.extend(["--rerun", str(directory), str(transcript)])
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = audit.main(args)
        self.assertEqual(err.getvalue(), "")
        self.assertNotIn(PRIVATE, out.getvalue())
        self.assertNotIn(str(self.root), out.getvalue())
        self.assertNotIn("example.invalid", out.getvalue())
        result = json.loads(out.getvalue())
        self.assertEqual((code, result["status"]), (audit.EXIT[expected], expected), result.get("reason"))
        return result

    def test_all_suites_read_only_and_empty_observations(self):
        original = self.batch()
        before = snapshot(self.root)
        result = self.check_cli("passed", *original)
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(result["binarySha256"], self.digest)
        self.assertEqual(result["inventory"], LATEST)
        self.assertEqual(self.keys, [f"H{n:03d}" for n in range(1, 115)])
        self.assertEqual(result["expectedCount"], len(SUITES))
        self.assertEqual(result["original"]["passed"], sorted(SUITES))
        self.assertIn("backup_keys", result["original"]["withoutObservations"])
        self.assertEqual(result["http"]["catalogCount"], 114)
        self.assertEqual(result["http"]["checkedOnBoth"], self.keys)
        self.assertEqual(result["http"]["missingOnEither"], [])
        self.assertEqual(result["http"]["outsidePhases"], ["H042", "H043"])
        for phase, (_, n, _, _) in matrix.PHASES.items():
            self.assertEqual(len(result["http"]["phases"][phase]["checkedOnBoth"]), n)
        # All captures alone still cannot establish a single run with explicit exits.
        inventory = self.check_cli("incomplete", original[0])
        self.assertEqual(inventory["httpBasis"], "captures_only")
        self.assertEqual(inventory["original"]["passed"], [])

    def test_cli_exit_codes_from_a_separate_process(self):
        complete, transcript = self.batch()
        failed, failure_log = self.batch(failures={"backup_keys": 1}, label="failed")
        retry, retry_log = self.batch(["backup_keys"], label="retry")
        before = snapshot(self.root)
        for code, status, args in (
            (0, "passed", [complete, "--transcript", transcript]),
            (1, "incomplete", [complete]),
            (1, "failed", [failed, "--transcript", failure_log]),
            (2, "invalid", [complete, "--transcript", failure_log]),
            (3, "passed_after_rerun", [failed, "--transcript", failure_log, "--rerun", retry, retry_log]),
        ):
            with self.subTest(status=status):
                result = subprocess.run(
                    [sys.executable, "-B", audit.__file__, "--binary", self.binary, *args],
                    cwd=self.root,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=20,
                )
                self.assertEqual(result.returncode, code)
                self.assertEqual(result.stderr, b"")
                self.assertEqual(json.loads(result.stdout)["status"], status)
                self.assertNotIn(PRIVATE.encode(), result.stdout)
                self.assertNotIn(b"example.invalid", result.stdout)
        self.assertEqual(snapshot(self.root), before)

    def test_empty_partial_and_orphan_evidence(self):
        empty = self.root / "empty"
        empty.mkdir()
        result = self.check_cli("incomplete", empty)
        self.assertEqual(result["missingSuites"], sorted(SUITES))
        folder, record = self.batch(["auth", "backup_keys"])
        result = self.check_cli("incomplete", folder, record)
        self.assertEqual(result["http"]["missingOnEither"], [])
        self.assertEqual(len(result["missingSuites"]), len(SUITES) - 2)
        (folder / "auth.json").unlink()
        (folder / "backup_keys.log").unlink()
        result = self.check_cli("incomplete", folder, record)
        self.assertEqual(result["original"]["missingEvidence"], ["auth", "backup_keys"])
        self.assertFalse(result["original"]["passed"])

    def test_failed_original_and_targeted_retry_have_separate_results(self):
        original = self.batch(failures={"auth": -9, "backup_keys": 1})
        failed = self.check_cli("failed", *original)
        self.assertEqual(failed["original"]["exits"]["auth"], -9)
        self.assertEqual(failed["unresolvedFailures"], ["auth", "backup_keys"])
        self.assertFalse(failed["missingSuites"])
        retry = self.batch(["auth"], label="retry")
        partial = self.check_cli("failed", *original, retry)
        self.assertEqual(partial["unresolvedFailures"], ["backup_keys"])
        other = self.batch(["backup_keys"], label="other")
        result = self.check_cli("passed_after_rerun", *original, retry, other)
        self.assertEqual(result["original"], failed["original"])
        self.assertEqual(result["originalHttp"], failed["http"])
        self.assertEqual(result["rerunPassed"], ["auth", "backup_keys"])
        self.assertFalse(result["unresolvedFailures"])
        self.assertFalse(result["http"]["missingOnEither"])

    def test_old_captures_rejected_in_original_and_retry_with_same_binary(self):
        original = self.batch(failures={"backup_keys": 1})
        retry = self.batch(["backup_keys"], label="retry")
        self.check_cli("passed_after_rerun", *original, retry)
        for folder, name in ((original[0], "auth"), (retry[0], "backup_keys")):
            path = folder / f"{name}.json"
            raw = path.read_bytes()
            for old in (LEGACY, LEGACY_PRODUCT, BACKEND, INITIAL, REFRESH, RULES, MAIN):
                with self.subTest(name=name, old=old):
                    write_json(path, json.loads(raw) | {"inventory": old})
                    result = self.check_cli("invalid", *original, retry)
                    self.assertEqual((result["reason"], result["suite"]), ("wrong_catalog", name))
            path.write_bytes(b'{"inventory":"' + LEGACY.encode() + b'",' + raw[1:])
            self.assertEqual(self.check_cli("invalid", *original, retry)["reason"], "duplicate_json_key")
            path.write_bytes(raw)

    def test_capture_sources_cannot_move_with_their_proof_while_routes_stay_unchanged(self):
        original = self.batch(["auth"])
        definition = "docs/product-inventory/features/F24.jsonl"
        api = "docs/api-v2.json"
        folder = self.root / "capture-source"
        sources = {path: (matrix.ROOT / path).read_bytes() for path in matrix.SOURCE_DIGESTS}
        for path in sources:
            (folder / path).parent.mkdir(exist_ok=True, parents=True)
        lines = sources[definition].splitlines()
        row = json.loads(lines[93])
        self.assertEqual(row["id"], "F24-094")
        lines[93] = json.dumps(row | {"failure": "obsolete"}).encode()
        altered = {path: content + b"\n" for path, content in sources.items()}
        altered[definition] = b"\n".join(lines) + b"\n"
        valid = matrix.PROOF.read_bytes()
        stale = self.root / "altered-lock.json"
        with mock.patch.object(matrix, "ROOT", folder), mock.patch.object(matrix, "PROOF", stale):
            for path in sources:
                reason = "wrong_contract_source" if path in (api, "docs/events-v2.json") else "wrong_catalog"
                for name, content in sources.items():
                    (folder / name).write_bytes(altered[name] if name == path else content)
                for paired in (False, True):
                    with self.subTest(path=path, paired=paired):
                        proof = json.loads(valid)
                        if paired:
                            proof["sources"][LATEST]["sha256"][path] = sha256(altered[path]).hexdigest()
                        write_json(stale, proof)
                        self.assertEqual(self.check_cli("invalid", *original)["reason"], reason)

    def test_stale_api_and_count_preserving_catalog_changes_are_rejected(self):
        original = self.batch(["auth"])
        valid = matrix.PROOF.read_bytes()
        api = "docs/api-v2.json"
        old_api = json.loads(INITIAL_PROOF.read_bytes())["sources"][BACKEND]["sha256"][api]
        proof = json.loads(valid)
        proof["sources"][LATEST]["sha256"][api] = old_api
        stale = self.root / "old-lock.json"
        write_json(stale, proof)
        with mock.patch.object(matrix, "PROOF", stale):
            self.assertEqual(self.check_cli("invalid", *original)["reason"], "wrong_contract_source")
            for field in ("devtoolSha256", "mergeBase"):
                proof = json.loads(valid)
                proof[field] = "0" * len(proof[field])
                write_json(stale, proof)
                self.assertEqual(self.check_cli("invalid", *original)["reason"], "wrong_catalog")
            proof = json.loads(valid)
            proof["sources"][LATEST]["sha256"]["docs/product-inventory/features/F24.jsonl"] = "0" * 64
            write_json(stale, proof)
            self.assertEqual(self.check_cli("invalid", *original)["reason"], "wrong_catalog")
        for field, old in (("PRODUCT", LEGACY_PRODUCT), ("CATALOG", LEGACY)):
            with mock.patch.object(matrix, field, old):
                self.assertEqual(self.check_cli("invalid", *original)["reason"], "wrong_catalog")
        web = matrix.read("contracts/web.jsonl")
        tasks = matrix.read("gaps/tasks.jsonl")
        sources = {"contracts/web.jsonl": web, "gaps/tasks.jsonl": tasks}
        with mock.patch.object(matrix, "read", side_effect=sources.__getitem__):
            web["H042"], web["H043"] = web["H043"], web["H042"]
            self.assertEqual(self.check_cli("invalid", *original)["reason"], "invalid_http_catalog")
            web["H042"], web["H043"] = web["H043"], web["H042"]
            # The previous 940-row schedule has exactly the same HTTP mappings.
            changed = ("F24-094", "F24-102", "F24-103", "F24-154")
            for key in changed:
                self.assertIs(tasks[key]["directChecks"], True)
                tasks[key]["directChecks"] = False
            self.assertEqual(self.check_cli("invalid", *original)["reason"], "phase_mapping_changed")
            for key in changed:
                tasks[key]["directChecks"] = True
            for task in tasks.values():
                task["operations"] = ["H042" if k == "H006" else k for k in task["operations"]]
            self.assertEqual(self.check_cli("invalid", *original)["reason"], "phase_mapping_changed")

    def test_cannot_pool_batches_or_overwrite_a_failure(self):
        original = self.batch(["auth", "backup_keys"], failures={"auth": 1})
        retry = self.batch(["auth"], label="retry")
        self.check_cli("incomplete", *original, retry)
        self.check_cli("invalid", *original, retry, retry)
        self.check_cli("invalid", *original, self.batch(["backup_keys"], label="passed"))
        self.check_cli("invalid", *original, self.batch(["doctor"], label="missing"))
        self.check_cli("invalid", original[0], None, retry)
        self.capture(original[0], "auth", self.pairs)
        self.check_cli("invalid", *original, retry)

    def test_truncated_duplicate_or_conflicting_runner_records(self):
        folder, record = self.batch(["auth", "backup_keys"])
        header, first, last = record.read_text().splitlines()
        record.write_text(f"{header}\n{first}\n")
        partial = self.check_cli("incomplete", folder, record)
        self.assertEqual(partial["original"]["terminal"], "incomplete")
        for bad in (
            [header, first, header, last],
            [header, first, first],
            [header, first, last.replace("auth", "backup_keys")],
            [header, first, last.replace("2/2", "2/3")],
            [header, first, last.replace("2/2", "1/2")],
            [header, first, last.replace("exit=0", "exit=yes")],
            [header, first, last.replace("auth", PRIVATE)],
            [header, first, last, "Failed suites: auth"],
            [header, first, last, PRIVATE],
        ):
            with self.subTest(record=len(bad)):
                record.write_text("\n".join(bad) + "\n")
                self.check_cli("invalid", folder, record)
        record.write_text(f"{header}\n{first}\n{last}")
        self.check_cli("invalid", folder, record)

    def test_inconsistent_failure_summary_or_failed_retry(self):
        folder, record = self.batch(["auth"], failures={"auth": 1})
        bad_retry = self.batch(["auth"], failures={"auth": 1}, label="retry")
        result = self.check_cli("failed", folder, record, bad_retry)
        self.assertEqual(result["unresolvedFailures"], ["auth"])
        self.assertEqual(result["rerunPassed"], [])
        content = record.read_text()
        record.write_text(content.replace("Failed suites: auth", "Failed suites: doctor"))
        self.check_cli("invalid", folder, record)
        record.write_text(content.split("Failed suites:")[0])
        self.check_cli("invalid", folder, record, bad_retry)

    def test_execution_error_must_match_a_failed_row(self):
        folder, record = self.batch(["auth"], failures={"auth": 1})
        header, row, end = record.read_text().splitlines()
        record.write_text(f"{header}\nExecution error auth {PRIVATE}\n{row}\n{end}\n")
        result = self.check_cli("failed", folder, record)
        self.assertEqual(result["original"]["failed"], ["auth"])
        record.write_text(f"{header}\nExecution error doctor {PRIVATE}\n{row}\n{end}\n")
        self.check_cli("invalid", folder, record)

    def test_wrong_candidate_in_runner_capture_retry_or_binary(self):
        folder, record = self.batch(["auth"])
        wrong = "0" * 64
        text = record.read_text()
        record.write_text(text.replace(self.digest, wrong))
        self.check_cli("invalid", folder, record)
        record.write_text(text)
        path = folder / "auth.json"
        data = json.loads(path.read_bytes())
        write_json(path, data | {"binarySha256": wrong})
        self.check_cli("invalid", folder, record)
        write_json(path, data)
        failed = self.batch(["auth"], failures={"auth": 1}, label="failed")
        record.write_text(text.replace(self.digest, wrong))
        self.check_cli("invalid", *failed, (folder, record))
        record.write_text(text)
        self.binary.write_bytes(b"new candidate")
        self.check_cli("invalid", folder, record)

    def test_reject_non_unique_fields_foreign_scripts_and_unexpected_files(self):
        folder, record = self.batch(["backup_keys"])
        path = folder / "backup_keys.json"
        valid = json.loads(path.read_bytes())
        for diff in (
            {"format": "v2"},
            {"inventory": "0" * 40},
            {"script": "test_rust_auth.py"},
            {"body": PRIVATE},
            {"script": f"../{PRIVATE}.py"},
            {"observations": {}},
        ):
            write_json(path, valid | diff)
            self.check_cli("invalid", folder, record)
        for raw in (b"{", b'{"x":NaN}', b'{"observations":[],' + json.dumps(valid).encode()[1:]):
            path.write_bytes(raw)
            self.check_cli("invalid", folder, record)
        write_json(path, valid)
        (folder / f"{PRIVATE}.log").write_text(PRIVATE)
        self.check_cli("invalid", folder, record)

    def test_reject_bad_observations(self):
        folder, record = self.batch(["auth"])
        good = ["H006", "rust", "checked", 200]
        for rows in (
            [good, good],
            [["H026", "rust", "checked", 200]],
            [["H007", "python", "checked", 201]],
            [["H006", "python", "checked", 202]],
            [["H006", "rust", "checked", 403]],
            [["H006", "rust", "checked", True]],
            [["H006", "rust", "checked", 200.0]],
            [["H006", "rust", "error", 600]],
            [["H006", "rust", "other", 99]],
            [["H006", "other", "checked", 201]],
            [[PRIVATE, "python", "checked", 200]],
            [{"body": PRIVATE}],
            [good[:3]],
        ):
            self.capture(folder, "auth", rows)
            self.check_cli("invalid", folder, record)

    def test_denial_placeholder_mixed_and_one_sided_checks_cannot_fill_phase(self):
        folder, record = self.batch()
        one_sided = [r for r in self.pairs if r[:2] != ["H006", "rust"]]
        self.capture(
            folder,
            "auth",
            one_sided
            + [
                ["H006", "rust", "rejected", 403],
                ["H006", "rust", "placeholder", 200],
                ["H006", "rust", "error", 503],
                ["H006", "mixed", "checked", 200],
            ],
        )
        result = self.check_cli("incomplete", folder, record)
        self.assertFalse(result["missingSuites"])
        http = result["http"]
        self.assertEqual(http["phases"]["P6"]["missing"], ["H006"])
        self.assertEqual(http["missingOnEither"], ["H006"])
        self.assertIn("H006", http["coverage"]["mixed"]["checked"])
        self.assertIn("H006", http["coverage"]["rust"]["observedWithoutCheck"])
        self.assertIn("H006", http["coverage"]["python"]["checked"])
        self.assertEqual(http["statuses"]["H006"]["rust"], [200, 401, 403, 503])
        self.assertEqual(http["statuses"]["H006"]["python"], [200, 401])

    def test_each_operation_outside_phases_requires_both_sides(self):
        folder, record = self.batch()
        for key, side in (("H042", "rust"), ("H043", "python")):
            with self.subTest(key=key, side=side):
                rows = [r for r in self.pairs if r[:2] != [key, side]]
                self.capture(folder, "auth", rows + [[key, "mixed", "checked", 200]])
                result = self.check_cli("incomplete", folder, record)
                self.assertEqual(result["original"]["passed"], sorted(SUITES))
                http = result["http"]
                self.assertTrue(all(not phase["missing"] for phase in http["phases"].values()))
                self.assertEqual(http["outsidePhases"], ["H042", "H043"])
                self.assertEqual(http["missingOnEither"], [key])
                self.assertEqual(http["checkedOnBoth"], [k for k in self.keys if k != key])
                self.assertIn(key, http["coverage"][side]["observedWithoutCheck"])

    def test_successful_retry_still_requires_full_http_catalog(self):
        original = self.batch(failures={"backup_keys": 1})
        missing = ["H042", "H043"]
        self.capture(original[0], "auth", [r for r in self.pairs if r[0] not in missing])
        retry = self.batch(["backup_keys"], label="retry")
        result = self.check_cli("incomplete", *original, retry)
        self.assertEqual(result["rerunPassed"], ["backup_keys"])
        self.assertEqual(result["unresolvedFailures"], [])
        self.assertEqual(result["originalHttp"]["missingOnEither"], missing)
        self.assertEqual(result["http"]["missingOnEither"], missing)
        self.assertEqual(len(result["http"]["checkedOnBoth"]), len(self.keys) - len(missing))

    def test_v2_anonymous_totals_and_both_side_arrays(self):
        folder, record = self.batch(["v2_contract"])
        log = folder / "v2_contract.log"
        good = json.loads(log.read_bytes())
        result = self.check_cli("incomplete", folder, record)
        self.assertFalse(result["http"]["checkedOnBoth"])
        for patch in (
            {"missing": [PRIVATE]},
            {"registered": 0},
            {"registered": float(len(self.keys))},
            {"validationFirst": True},
            {"anonymous": {"401": 1}},
            {"placeholders": [PRIVATE]},
        ):
            write_json(log, good | {"rust": good["rust"] | patch})
            self.check_cli("invalid", folder, record)
        write_json(log, {"rust": good["rust"]})
        self.check_cli("invalid", folder, record)
        write_json(log, good)
        data = json.loads((folder / "v2_contract.json").read_bytes())
        self.capture(folder, "v2_contract", data["observations"][1:])
        self.check_cli("invalid", folder, record)

    def test_terminal_evidence_and_build_identity(self):
        folder, record = self.batch(["platform_package", "soak"])
        self.check_cli("incomplete", folder, record)
        path = folder / "soak.log"
        good = json.loads(path.read_bytes())
        for patch in (
            {"complete": False},
            {"complete": 1},
            {"elapsedSeconds": 12},
            {"kind": "baseline-24h"},
            {"build": self.build | {"observerSha256": None}},
            {"build": self.build | {"binarySha256": "a" * 64}},
            {"build": self.build | {"frontendSha256": "b" * 64}},
        ):
            write_json(path, good | patch)
            self.check_cli("invalid", folder, record)
        write_json(path, good)
        pkg = folder / "platform_package.log"
        write_json(pkg, json.loads(pkg.read_bytes()) | {"executableBytes": 0})
        self.check_cli("invalid", folder, record)

    def test_transfer_and_upgrade_require_their_own_complete_evidence(self):
        folder, record = self.batch(["upgrade_rehearsal", "transfer"])
        self.check_cli("incomplete", folder, record)
        log = folder / "upgrade_rehearsal.log"
        good = json.loads(log.read_bytes())
        rows = good["cases"]
        for patch in (
            {"candidateSha256": "0" * 64},
            {"backupProvider": "previous"},
            {"previousSha256": self.digest},
            {"cases": rows[:-1]},
            {"cases": rows[::-1]},
            {"cases": [rows[0] | {"backups": False}, *rows[1:]]},
            {"cases": [rows[0] | {"route": "stage-restore"}, *rows[1:]]},
        ):
            write_json(log, good | patch)
            self.check_cli("invalid", folder, record)
        for change in (
            {"backups": 1},
            {"route": "stage-restore"},
            {"sourceUnchanged": 1},
            {"schema": 25.0},
            {"personalCopied": False},
            {"preview": "released"},
            {"authorization": "isolated"},
        ):
            write_json(log, good | {"cases": [rows[0], rows[1] | change, *rows[2:]]})
            self.check_cli("invalid", folder, record)
        write_json(log, good)
        transfer = folder / "transfer.log"
        line = transfer.read_text()
        for data in ("PASS\n", line.replace("same-OS", "cross-OS"), line + line):
            transfer.write_text(data)
            self.check_cli("invalid", folder, record)
        transfer.write_text(line)
        log.write_text("PASS\n" + json.dumps(good) + "\n")
        self.check_cli("invalid", folder, record)

    def test_truncated_or_failed_log_cannot_pass(self):
        folder, record = self.batch(["auth"])
        log = folder / "auth.log"
        for text in (
            "",
            "PASS",
            "PASS\nrunning\n",
            "not passed\n",
            "FAILED\nPASS\n",
            "Traceback (most recent call last):\nPASS\n",
        ):
            log.write_text(text)
            self.check_cli("invalid", folder, record)
        log.write_text(f"PASS: models\noperations ['{PRIVATE}']\n")
        self.check_cli("incomplete", folder, record)

    def test_links_and_special_files_refused(self):
        folder, record = self.batch(["auth"])
        alias = self.root / "alias"
        alias.symlink_to(folder, target_is_directory=True)
        self.check_cli("invalid", alias, record)
        log = folder / "auth.log"
        saved = log.rename(self.root / "saved")
        log.symlink_to(saved)
        self.check_cli("invalid", folder, record)
        log.unlink()
        os.link(saved, log)
        self.check_cli("invalid", folder, record)
        log.unlink()
        os.mkfifo(log)
        self.check_cli("invalid", folder, record)

    def test_argument_and_io_errors_never_echo_inputs(self):
        self.check_cli("invalid", self.root / PRIVATE)
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(audit.main([PRIVATE, "--" + PRIVATE]), 2)
            for option in ("--binary", "--transcript"):
                self.assertEqual(
                    audit.main([PRIVATE, "--binary", PRIVATE, option, PRIVATE, option, PRIVATE]), 2
                )
        self.assertNotIn(PRIVATE, out.getvalue() + err.getvalue())

    def test_explicit_runner_log_in_directory_and_terminal_variants(self):
        folder, record = self.batch(["backup_keys", "reconciliation", "vault_restart"])
        record = record.rename(folder / "runner.log")
        (folder / "backup_keys.log").write_text("F24-043 bidirectional key envelope checks passed\n")
        (folder / "reconciliation.log").write_text(
            "F24-142 authorization previews match Python and refuse stale grants\n"
        )
        (folder / "vault_restart.log").write_text("PASS: models\nVault restarts, synthetic checks passed\n")
        result = self.check_cli("incomplete", folder, record)
        self.assertEqual(result["original"]["passed"], ["backup_keys", "reconciliation", "vault_restart"])
        self.check_cli("invalid", folder, folder / "backup_keys.log")


if __name__ == "__main__":
    unittest.main()
