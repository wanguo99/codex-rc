"""Offline only. Check static FE10 oracles and synthetic two-group receipts."""

import argparse
from collections import defaultdict
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import archive_results
import archive_triage as tr
import candidate_rust_archive as lab
import observations as obs
import rust_archive as driver
import rust_archive_results as validator
from batch import BE, FE, INT, ROOT, read_pins

OLD = ROOT / "integration/batches/007.json"
PREVIOUS = ROOT / "docs/acceptance/007"


def attempt(name, run, failed):
    return run, dict(job=name, run=run, status="failed" if failed else "observed")


class CandidateRust(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pins = read_pins(ROOT / "integration/batches/010.json")
        # Exercise the real 010 Git objects even before its full matrix is approved.
        with (
            patch.object(tr, "matrix_inputs", return_value=({"batch": "1" * 32}, {})),
            patch.dict(tr.CANDIDATES, {lab.NUMBER: ("1" * 32, "1" * 64)}),
        ):
            cls.index = lab.definitions(cls.pins)
        cls.known = cls.index[0]
        cls.reference = lab.checked(PREVIOUS / "matrix.json")

    def test_frozen_history_no_older_results(self):
        self.assertEqual(len(self.known), 2283)
        self.assertEqual(len({t.entry for t in self.known.values()}), 302)
        self.assertEqual({t.number for t in self.known.values()}, {lab.NUMBER})
        self.assertEqual(sum(bool(t.controls) for t in self.known.values()), 522)
        self.assertEqual(len(self.index[1]), 7158)
        self.assertEqual(self.pins, lab.PINS)
        self.assertEqual(self.pins[FE], "7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f")
        with self.assertRaises(ValueError):
            lab.definitions(self.pins | {FE: "0ccced6b9ea7f49d4e9d5ffa6eedbfce181e2d9b"})
        for number in ("001", "007", "008", "009"):
            with self.assertRaises(ValueError):
                lab.definitions(read_pins(ROOT / f"integration/batches/{number}.json"))
        with patch.object(lab, "TOOLKIT", "0" * 40), self.assertRaises(ValueError):
            lab.definitions(self.pins)

    def test_original_commands_share_the_official_matrix_gate(self):
        for group in "CD":
            if lab.NUMBER in obs.NUMBERS:
                proof = driver.reviewed_sources(self.pins, group)
                self.assertEqual(proof["batch"], obs.NUMBERS[lab.NUMBER])
                self.assertEqual(set(proof["groups"]), set("ABCD"))
            else:
                with self.assertRaises(ValueError):
                    driver.reviewed_sources(self.pins, group)
        if lab.NUMBER in obs.NUMBERS:
            self.assertEqual(lab.definitions(self.pins), self.index)

    def test_only_whole_candidate_permitted_before_importing_the_toolkit(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            pins = root / f"integration/batches/{lab.NUMBER}.json"
            pins.parent.mkdir(parents=True)
            pins.write_text(json.dumps(self.pins))
            evidence = root / "docs/acceptance" / lab.NUMBER
            evidence.mkdir(parents=True)
            path = evidence / "matrix.json"
            matrix = dict(
                batch="1" * 32,
                groups={k: {} for k in "ABCD"},
                branches={b: {"commit": c} for b, c in self.pins.items()},
            )
            path.write_text(json.dumps(matrix))
            with (
                patch.object(lab, "ROOT", root),
                patch.object(lab, "git", return_value=lab.TOOLKIT.encode()),
                patch.object(obs, "inputs_for", return_value=(matrix, {})),
            ):
                with self.assertRaises(ValueError):
                    driver.reviewed_sources(self.pins, "C")
                with (
                    patch.dict(obs.MATRICES, {matrix["batch"]: lab.digest(path)}),
                    patch.dict(obs.NUMBERS, {lab.NUMBER: matrix["batch"]}),
                ):
                    for group in "CD":
                        self.assertEqual(driver.reviewed_sources(self.pins, group), matrix)
                    for ref in (BE, FE, INT, "main"):
                        with self.assertRaises(ValueError):
                            driver.reviewed_sources(self.pins | {ref: "2" * 40}, "C")
                    with self.assertRaises(ValueError):
                        lab.reviewed(self.pins, "A")
                    with patch.object(driver, "WORKER_007", "a" * 64), self.assertRaises(ValueError):
                        lab.reviewed(self.pins, "C")
                    with patch.dict(matrix, {"groups": dict.fromkeys("BD")}), self.assertRaises(ValueError):
                        lab.reviewed(self.pins, "D")
                    path.write_text(json.dumps(matrix) + "\n")
                    with self.assertRaises(ValueError):
                        lab.reviewed(self.pins, "D")
                    path.write_text(json.dumps(matrix))
                    (evidence / "increment.json").touch()
                    with self.assertRaises(ValueError):
                        lab.reviewed(self.pins, "D")

    def test_one_disjoint_replay_per_failure_and_none_after_observation(self):
        rows = {
            "a": [attempt("a", 1, False)],
            "b": [attempt("b", 1, True), attempt("b", 3, True)],
            "c": [attempt("c", 1, True), attempt("c", 2, False)],
        }
        names = rows.keys()
        self.assertEqual(lab.complete(rows, names), {"b", "c"})
        self.assertEqual(lab.complete({"a": rows["a"]}, {"a"}), set())
        for bad in (
            {"a": []},
            {"b": rows["b"][:1]},
            {"b": [*rows["b"], attempt("b", 4, False)]},
            {"a": [*rows["a"], attempt("a", 4, False)]},
            {"b": [rows["b"][0], attempt("b", 1, False)]},
            {"a": rows["b"]},
            {"a": [attempt("a", 2, False)]},
            {"d": []},
        ):
            with self.assertRaises(ValueError):
                lab.complete(rows | bad, names)

    def synthetic(self, a):
        group = a.group
        matrix = self.reference
        proof = matrix["groups"][group]
        pins = read_pins(OLD)
        cfg = dict(
            batch=matrix["batch"],
            commit=pins[FE],
            main=pins["main"],
            group=group,
            run=proof["run"],
            sha256=proof["frontendSha256"],
            rust=pins[BE],
            python=matrix["sources"]["backend"]["tree"],
            web=matrix["sources"]["frontend" if group == "C" else "rust-frontend"]["tree"],
            worker=driver.WORKER_007,
            binary=proof["binarySha256"],
            pilots=[],
        )
        jobs = sorted(self.known)
        history = defaultdict(list)
        results = []
        runs = []
        for no, items in enumerate((jobs, [jobs[1]], [jobs[0]])[: len(a.runs)], 1):
            errors = 0
            for line, name in enumerate(items, 1):
                row = dict(
                    job=name,
                    engine=name.rsplit("-", 1)[1],
                    version="1",
                    run=no,
                    line=line,
                    rawSha256="a" * 64,
                    logSha256="b" * 64,
                )
                if name == jobs[0] or (no == 1 and name == jobs[1]):
                    errors += 1
                    row.update(
                        status="failed",
                        reason="capture",
                        failure="timeout",
                        affected=list(self.known[name].expected),
                    )
                else:
                    row.update(status="observed", labels={})
                history[name].append(row)
                results.append(row)
            runs.append(
                dict(
                    run=no,
                    received=len(items),
                    failures=errors,
                    snapshotSha256="a" * 64,
                    resultsSha256="b" * 64,
                )
            )
        pending = sorted(n for n, h in history.items() if h[-1]["status"] == "failed")
        archive_results.publish(
            a.dest, group, cfg, dict(requireAll=True, exit=1), runs, results, history, pending, False
        )
        (a.retry_dir / f"retry-{group}.txt").write_text("".join(n + "\n" for n in pending))

    def test_export_requires_complete_retry_union_and_scoped_contrast(self):
        with (
            TemporaryDirectory() as tmp,
            redirect_stdout(StringIO()),
            patch.object(lab, "reviewed", return_value=self.reference),
            patch.object(lab, "definitions", return_value=self.index),
            patch.object(validator, "main", side_effect=self.synthetic),
            patch.object(tr, "browser", return_value=({}, [], {"joint.jsonl": "test"})) as browser,
        ):
            root = Path(tmp).resolve()
            evidence = root / "evidence"
            evidence.mkdir()
            for name in ("matrix.json", "versions.json"):
                (evidence / name).write_bytes((PREVIOUS / name).read_bytes())
            for g in "CD":
                args = argparse.Namespace(
                    group=g,
                    pins=OLD,
                    checkout=root / "fe",
                    matrix=root / "matrix",
                    runs=[1, 2],
                    dest=evidence / f"archive-{g}",
                    retry_dir=root / "pending",
                )
                with self.assertRaisesRegex(ValueError, "Missing or repeated"):
                    lab.audit(args)
                self.assertFalse(args.dest.exists())
                self.assertFalse((args.retry_dir / f"retry-{g}.txt").exists())
                args.runs.append(3)
                lab.audit(args)
                summary = lab.checked(args.dest / "summary.json")
                self.assertEqual(summary["first"]["failed"], 2)
                self.assertEqual(summary["latest"]["failed"], 1)
                self.assertEqual(summary["retryAfterFailure"], 1)
                self.assertEqual(summary["archiveExit"], 1)
                with self.assertRaises(ValueError):
                    lab.audit(args)
            dst = root / "compare"
            lab.compare(
                argparse.Namespace(
                    pins=OLD, evidence=evidence, dest=dst, retry_dir=root / "targets", with_python=False
                )
            )
            self.assertEqual(browser.call_count, 2)
            self.assertFalse(browser.call_args.kwargs["partial"])
            data = lab.checked(dst / "summary.json")
            self.assertEqual(data["failures"], lab.digest(dst / "failures.tsv"))
            self.assertEqual(set(data["archives"]), {"C", "D"})
            for g in "CD":
                self.assertEqual(data["groups"][g]["initial"], 2)
                self.assertEqual(data["groups"][g]["retry"]["all"]["count"], 1)
                self.assertEqual(
                    (root / f"targets/all-{g}.txt").read_bytes(),
                    (root / f"pending/retry-{g}.txt").read_bytes(),
                )
                self.assertEqual((root / f"targets/retry-{g}.txt").read_bytes(), b"")
            with self.assertRaises(ValueError):
                lab.load_archive(
                    evidence / "archive-C", "D", self.reference, read_pins(OLD), self.known, self.index[1]
                )


if __name__ == "__main__":
    unittest.main()
