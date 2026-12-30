"""Offline-only H054 tests. Use an in-memory three-table model and generated counters."""

from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
import sqlite3
import unittest
from unittest.mock import patch

import batch_integrity as lab
from batch import git
from batch_integrity_probe import CASES, FINISHED, PREFIX, prepare_copy, snapshot


def seed():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE central_operations(target_id TEXT, operation_id TEXT, action TEXT, state TEXT,
                                        fingerprint TEXT, PRIMARY KEY(target_id, operation_id));
        CREATE TABLE central_batches(target_id TEXT, batch_id TEXT, fingerprint TEXT, item_count INTEGER,
                                     PRIMARY KEY(target_id,batch_id));
        CREATE TABLE central_batch_members(target_id TEXT, batch_id TEXT, decision TEXT, fingerprint TEXT,
                    FOREIGN KEY(target_id,batch_id) REFERENCES central_batches(target_id,batch_id));
        INSERT INTO central_operations VALUES('t','resume-id','resume','confirmed','seed');
        INSERT INTO central_batches VALUES('t','b','manifest',1);
        INSERT INTO central_batch_members VALUES('t','b','skipped','member');
    """)
    return db


def fixture(group, case):
    expected = case in ("normal", "restored") or case == "damaged" and group in "AB"
    return dict(
        group=group,
        case=case,
        h054=200 if expected else 404,
        h068=200,
        newEpoch=True,
        members=1 if expected else None,
        hasItems=expected,
        exactView=expected,
        rows=[1, int(case != "missing"), int(case not in ("missing", "short"))],
        tablesUnchanged=True,
        authentications=1,
        nativeArchive=0,
        nativeResponses=0,
    )


def logs(rows, end=True):
    lines = [PREFIX + json.dumps(row) for row in rows]
    return ("\n".join([*lines, "unpublished fixture details", *([FINISHED] if end else [])]) + "\n").encode()


class Copies(unittest.TestCase):
    def test_control_and_restore_unchanged_and_failures_isolated(self):
        with closing(seed()) as original:
            base = snapshot(original)
            for case in CASES:
                with self.subTest(case=case), closing(sqlite3.connect(":memory:")) as copy:
                    original.backup(copy)
                    copy.execute("PRAGMA foreign_keys=ON")
                    actual = prepare_copy(copy, case, "t", "b", "resume-id")
                    self.assertEqual(snapshot(original), base)
                    self.assertEqual(actual[0], base[0])
                    if case == "missing":
                        self.assertEqual(actual[1:], ([], []))
                    elif case == "short":
                        self.assertEqual(actual[1:], (base[1], []))
                    elif case == "damaged":
                        self.assertEqual(
                            actual[1:], ([("t", "b", "seed", 1)], [("t", "b", "skipped", "seed")])
                        )
                    else:
                        self.assertEqual(actual, base)

    def test_refuse_different_or_non_skipped_batches_before_modification(self):
        for kind, target, batch, operation in (
            ("short", "wrong", "b", "resume-id"),
            ("missing", "t", "other", "resume-id"),
            ("damaged", "t", "b", "other"),
            ("unknown", "t", "b", "resume-id"),
        ):
            with closing(seed()) as db:
                original = snapshot(db)
                with self.assertRaises((ValueError, AssertionError)):
                    prepare_copy(db, kind, target, batch, operation)
                self.assertEqual(snapshot(db), original)
        with closing(seed()) as db:
            db.execute("UPDATE central_batch_members SET decision='admitted'")
            db.commit()
            original = snapshot(db)
            with self.assertRaises(AssertionError):
                prepare_copy(db, "missing", "t", "b", "resume-id")
            self.assertEqual(snapshot(db), original)

    def test_partial_damage_rolls_back_when_one_row_is_already_stale(self):
        with closing(seed()) as db:
            db.execute("UPDATE central_batch_members SET fingerprint='seed'")
            db.commit()
            prior = snapshot(db)
            with self.assertRaises(AssertionError):
                prepare_copy(db, "damaged", "t", "b", "resume-id")
            self.assertEqual(snapshot(db), prior)


class Reports(unittest.TestCase):
    def test_status_differences_preserved_and_not_reported_as_product_passes(self):
        for group in "ABCD":
            source = [fixture(group, name) for name in CASES]
            raw = logs(source)
            actual = lab.parse(group, 0, raw)
            self.assertTrue(actual["checkedBackup"] and actual["matchesExpectedReads"])
            self.assertEqual(actual["log"], sha256(raw).hexdigest())
            self.assertNotIn("unpublished", json.dumps(actual))
            self.assertNotIn("passed", actual)
            self.assertEqual(
                [r["h054"] for r in actual["cases"]], [200, 404, 404, 200 if group in "AB" else 404, 200]
            )
            for fields in (
                dict(h054=503),
                dict(exactView=False),
                dict(nativeArchive=1),
                dict(nativeResponses=1),
            ):
                altered = deepcopy(source)
                altered[-1].update(fields)
                self.assertFalse(lab.parse(group, 0, logs(altered))["matchesExpectedReads"])

    def test_retain_incomplete_attempt_and_reject_false_completion(self):
        prefix = [fixture("A", name) for name in CASES[:2]]
        failure = lab.parse("A", 124, logs(prefix, end=False))
        self.assertEqual(len(failure["cases"]), 2)
        self.assertFalse(failure["checkedBackup"] or failure["matchesExpectedReads"])
        good = logs([fixture("A", name) for name in CASES])
        for raw in (
            logs(prefix),
            logs(prefix, end=False),
            logs(prefix[::-1]),
            good + good,
            good.replace(b'"group": "A"', b'"group":"A","group":"A"'),
            good.replace(b'"case": "damaged"', b'"case":"short"'),
            good.replace(b'"group": "A"', b'"group":"B"'),
        ):
            with self.assertRaises(ValueError):
                lab.parse("A", 0, raw)
        self.assertFalse(lab.parse("A", 1, good)["matchesExpectedReads"])

    def test_reject_unconfirmed_scope_mutations_wrong_counts_and_private_fields(self):
        for changed in (
            dict(h068=404),
            dict(authentications=0),
            dict(authentications=True),
            dict(newEpoch=False),
            dict(h054=200.0),
            dict(rows=[1, 0, 0]),
            dict(rows=[1, True, 1]),
            dict(members=True),
            dict(tablesUnchanged=False),
            dict(nativeArchive=False),
            dict(detail="extra"),
            dict(hasItems=False),
            dict(members=2),
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                lab.validate("A", "normal", fixture("A", "normal") | changed)
        self.assertFalse(
            lab.validate("D", "damaged", fixture("D", "damaged") | dict(hasItems=True, members=0))
        )


class Provenance(unittest.TestCase):
    def test_published_matrix_matches_all_twenty_clean_starts(self):
        folder = lab.ROOT / "docs/acceptance/007"
        matrix = lab.read(folder / "matrix.json")
        report = lab.read(folder / "batch-integrity.json")
        self.assertEqual(report["matrix"], lab.digest(folder / "matrix.json"))
        self.assertEqual(report["batch"], matrix["batch"])
        self.assertEqual(report["pins"], {k: v["commit"] for k, v in matrix["branches"].items()})
        self.assertEqual(set(report["groups"]), set("ABCD"))
        self.assertEqual(report["skippedFixture"], lab.FIXTURE)
        for name, code in report["tools"].items():
            self.assertEqual(lab.digest(lab.ROOT / "integration" / name), code)
        for group, result in report["groups"].items():
            for key in ("run", "binarySha256", "frontendSha256"):
                self.assertEqual(result[key], matrix["groups"][group][key])
            self.assertEqual(result["exit"], 0)
            self.assertTrue(result["checkedBackup"])
            self.assertTrue(result["matchesExpectedReads"])
            self.assertEqual([row["case"] for row in result["cases"]], list(CASES))
            for row in result["cases"]:
                self.assertIs(row.pop("matchesExpectedRead"), True)
                self.assertTrue(lab.validate(group, row["case"], row))

    def test_only_007_and_original_helpers(self):
        folder = lab.ROOT / "docs/acceptance/007"
        matrix = lab.read(folder / "matrix.json")
        pins = lab.read_pins(lab.ROOT / "integration/batches/007.json")
        self.assertEqual(lab.digest(folder / "matrix.json"), lab.MATRIX)
        self.assertEqual(
            sha256(git(lab.ROOT, "show", pins[lab.BE] + ":scripts/test_rust_p0_routes.py")).hexdigest(),
            lab.FIXTURE,
        )
        for name, expected in lab.HELPERS.items():
            self.assertEqual(lab.digest(lab.ROOT / "integration" / name), expected)
        versions = lab.read(folder / "versions.json")
        source = (versions, matrix["sources"], lab.read(folder / "freeze.json"))
        proofs = matrix["groups"]
        binaries = {folder / group / "backend/codex-rc": proofs[group]["binarySha256"] for group in "ABCD"}
        actual = lab.digest

        def local(path):
            return binaries[path] if path in binaries else actual(path)

        with (
            patch.object(lab, "context", return_value=source) as context,
            patch.object(lab, "checked_group", side_effect=lambda _, __, g: (folder / g, proofs[g])),
            patch.object(lab, "digest", side_effect=local),
        ):
            self.assertEqual(set(lab.inputs(folder, "ABCD")[2]), set("ABCD"))
            for groups in ("", "AA", "E"):
                with self.assertRaises(ValueError):
                    lab.inputs(folder, groups)
            copies = proofs["D"]
            proofs["D"] = proofs["C"]
            with self.assertRaises(ValueError):
                lab.inputs(folder, "D")
            proofs["D"] = copies
            context.return_value = (versions, source[1], source[2] | dict(snapshot="wrong"))
            with self.assertRaises(ValueError):
                lab.inputs(folder, "A")


if __name__ == "__main__":
    unittest.main()
