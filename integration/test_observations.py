"""Do not infer a passed W from a failed invocation, an indirect link or another batch."""

from argparse import Namespace
from collections import Counter
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import observations as obs
from observations import (
    archived_labels,
    business_tables,
    catalogue,
    check_labels,
    history,
    interaction_state,
)

CODE = "W11-044"
MORE = "W14-049"
IDS = {CODE, MORE}
NAME = "probe-rust-chromium"
ACCEPTANCE = obs.ROOT / "docs/acceptance"
INDEX = obs.ROOT / "docs/comparison/001"
PINS = obs.ROOT / "integration/batches"


def job(status="observed", run=1, **attrs):
    row = dict(
        job=NAME, engine="chromium", line=1, run=run, rawSha256="0" * 64, logSha256="1" * 64, status=status
    )
    if status == "failed":
        row["affected"] = [CODE]
    else:
        row.update(version="158.0.0", reason=None, labels={"assertion": [CODE]})
    return {**row, **attrs}


def metadata(rows):
    retry = (NAME + "\n") if rows[-1]["status"] == "failed" else ""
    return dict(
        runs=[dict(run=i, received=1, failures=int(r["status"] == "failed")) for i, r in enumerate(rows, 1)],
        first={rows[0]["status"]: 1},
        latest={rows[-1]["status"]: 1},
        partial=True,
        present=1,
        distinctLatest={k: len(v) for k, v in rows[-1].get("labels", {}).items()},
        archiveExit=int(any(r["status"] == "failed" for r in rows)),
        retryAfterFailure=int(len(rows) > 1 and rows[-1]["status"] == "observed"),
        retrySha256=hashlib.sha256(retry.encode()).hexdigest(),
    )


class JointBatches(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pins = obs.read_pins(PINS / "007.json")
        cls.folder = ACCEPTANCE / "007"
        cls.matrix, cls.mapping = obs.inputs_for(cls.folder, cls.pins)
        cls.features, cls.interactions, cls.units = obs.definitions(INDEX, include_units=False)
        cls.ids = {r["W"] for r in cls.interactions} | {r["F"] for r in cls.features}

    def test_only_reference_ids_cross_the_batch_boundary(self):
        old = obs.read_pins(PINS / "001.json")
        folder = ACCEPTANCE / "001"
        original, mapping = obs.inputs_for(folder, old)
        self.assertIsNone(mapping)
        self.assertEqual(self.mapping["batch"], original["batch"])
        self.assertEqual(self.mapping["inventory"]["commit"], old["main"])
        self.assertFalse(self.units)
        self.assertTrue(obs.definitions(INDEX)[2])
        for group in "ABCD":
            _, rows, inputs = obs.browser(folder, group, original, self.ids)
            self.assertTrue(rows and "core.jsonl" in inputs)
        with self.assertRaises(ValueError):
            obs.inputs_for(self.folder, old)
        with self.assertRaises(ValueError):
            obs.inputs_for(folder, self.pins)
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "matrix.json").write_bytes((self.folder / "matrix.json").read_bytes())
            (root / "versions.json").write_bytes((folder / "versions.json").read_bytes())
            with self.assertRaisesRegex(ValueError, "version manifest"):
                obs.inputs_for(root, self.pins)

    def test_all_43_suites_require_their_exact_group_and_device_sets(self):
        def synthetic(folder, inputs):
            for key, suite in obs.SUITES.items():
                name = key + ".jsonl"
                inputs[name] = "a" * 64
                rows = [
                    dict(
                        group=g,
                        case=case,
                        engine=engine,
                        view=view,
                        passed=False,
                        exit=1,
                        assets=False,
                        checks=[],
                        reason="fixture-or-report",
                        failure="unverified",
                        batch=obs.JOINT,
                        run=self.matrix["groups"][g]["run"],
                    )
                    for g, case, engine, view in suite.scope()
                ]
                yield name, rows

        with patch.object(obs, "browser_files", synthetic):
            for g, count in zip("ABCD", (1069, 1045, 1072, 1064), strict=True):
                index, rows, _, additional, detail = obs.joint_browser(self.folder, g, self.matrix, self.ids)
                self.assertEqual(len(rows), count)
                self.assertFalse(index or additional)
                self.assertEqual(len(detail["primary"]), 43)

    def test_foreign_rows_missing_profiles_and_repeat_substitution(self):
        name = "draft-loss.jsonl"
        rows = list(map(json.loads, (self.folder / name).read_bytes().splitlines()))
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()

            def read(entries, partial=True):
                (root / name).write_text("".join(json.dumps(r) + "\n" for r in entries))
                return obs.browser(root, "A", self.matrix, self.ids, partial=partial)

            _, initial, files = read(rows)
            self.assertEqual(len(initial), 12)
            self.assertEqual(set(files), {name})
            (root / "draft-repeat.jsonl").write_bytes((root / name).read_bytes())
            self.assertEqual(read(rows)[1], initial)
            with self.assertRaisesRegex(ValueError, "Incomplete 007"):
                read(rows, partial=False)
            for entries in (
                rows[1:],
                rows + [rows[0]],
                [*rows[:-1], rows[-1] | {"batch": obs.ORIGINAL}],
                [*rows[:-1], rows[-1] | {"run": self.matrix["groups"]["A"]["run"]}],
            ):
                with self.assertRaises(ValueError):
                    read(entries)
            (root / "draft-repeat.jsonl").write_bytes((ACCEPTANCE / "001/clients.jsonl").read_bytes())
            with self.assertRaises(ValueError):
                read(rows)

    def test_007_partial_index_uses_its_own_archive_and_no_001_verdict(self):
        g = "C"
        proof = self.matrix["groups"][g]
        item = job(job="pair_probe-rust-chromium", labels={"assertion": ["W09-106"]})
        meta = metadata([item])
        meta["runs"][0].update(snapshotSha256="4" * 64, resultsSha256="5" * 64)
        names = obs.archived_jobs(self.pins[obs.FE])
        self.assertEqual((len(names["python"]), len(names["rust"])), (2556, 2283))
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            jobs = root / "jobs.jsonl"
            jobs.write_text(json.dumps(item) + "\n")
            meta.update(
                group=g,
                batch=obs.JOINT,
                expected=obs.HISTORY[g],
                main=self.pins["main"],
                commit=self.pins[obs.FE],
                run=proof["run"],
                sha256=proof["frontendSha256"],
                python=self.matrix["sources"]["backend"]["tree"],
                web=self.matrix["sources"]["frontend"]["tree"],
                jobsSha256=obs.digest(jobs),
                binary=proof["binarySha256"],
                rust=self.pins[obs.BE],
                worker=obs.WORKER_007,
            )
            summary = root / "summary.json"
            summary.write_text(json.dumps(meta))
            args = Namespace(
                group=g,
                pins=PINS / "007.json",
                folder=self.folder,
                index=INDEX,
                partial=True,
                archive=root,
                out=root / "index",
            )
            with redirect_stdout(StringIO()):
                obs.report(args)
            result = json.loads((args.out / "results.json").read_text())
            self.assertEqual(result["batch"], obs.JOINT)
            self.assertEqual(result["mapping"], self.mapping)
            self.assertEqual(result["counts"]["active"], 7152)
            self.assertEqual(result["counts"]["features"], 1442)
            self.assertNotIn("python", result["counts"]["sources"])
            self.assertNotIn("units/python.tsv", result["definitions"])
            self.assertIn("draft-repeat.jsonl", result["joint"]["additional"])
            self.assertNotIn("draft-repeat.jsonl", result["inputs"])
            for field in ("batch", "run", "worker", "sha256", "binary", "commit", "rust", "jobsSha256"):
                summary.write_text(json.dumps(meta | {field: "different"}))
                with self.subTest(field=field), self.assertRaises(ValueError):
                    obs.archive(root, g, self.matrix, self.pins, True, self.ids)
            jobs.write_text(json.dumps(item | {"job": "pair_probe-python-chromium"}) + "\n")
            summary.write_text(json.dumps(meta | {"jobsSha256": obs.digest(jobs)}))
            with self.assertRaisesRegex(ValueError, "archive job"):
                obs.archive(root, g, self.matrix, self.pins, True, self.ids)


class ObservationTests(unittest.TestCase):
    def test_original_failure_and_retest_are_both_queryable(self):
        entries = [job("failed"), job(run=2)]
        result = archived_labels(history(entries, metadata(entries), IDS, "C"))
        self.assertEqual(result[CODE]["first"], {1})
        self.assertEqual(result[CODE]["assertion"], {2})
        self.assertFalse(result[CODE]["affected"])
        self.assertEqual(interaction_state(catalogue()[CODE], result[CODE]), "部分验证")

    def test_rejected_jobs_have_no_positive_labels(self):
        rows = [job("failed")]
        observed = archived_labels(history(rows, metadata(rows), IDS, "D"))
        self.assertEqual(observed[CODE]["affected"], {1})
        self.assertEqual(interaction_state(catalogue()[CODE], observed[CODE]), "未测试")
        with self.assertRaises(ValueError):
            history([job("failed", labels={"native": [CODE]})], metadata(rows), IDS, "D")

    def test_unknown_ids_duplicates_and_partial_promotions_are_rejected(self):
        for rows in (
            [job(), job(run=2)],
            [job(labels={"assertion": ["W99-099"]})],
            [job(labels={"other": [CODE]})],
            [job(line=4)],
            [job(logSha256="x")],
            [job("failed"), job("failed", run=1)],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                history(rows, metadata(rows), IDS, "C")
        rows = [job()]
        with self.assertRaises(ValueError):
            history(rows, dict(metadata(rows), partial=False), IDS, "C")

    def test_controlled_and_indirect_labels_are_separate(self):
        rows = [
            job(
                labels={
                    "assertion": [CODE],
                    "controlled-text": [CODE],
                    "derived": [MORE],
                    "negative-label": [MORE],
                }
            )
        ]
        observed = archived_labels(history(rows, metadata(rows), IDS, "C"))
        self.assertEqual(observed[CODE]["conditional"], {1})
        self.assertFalse(observed[CODE]["assertion"])
        self.assertTrue(observed[MORE]["indirect"])
        self.assertEqual(interaction_state(catalogue()[MORE], observed[MORE]), "未测试")

    def test_failed_browser_row_never_creates_a_direct_reference(self):
        out = catalogue()
        r = dict(
            case="clients",
            engine="webkit",
            view="touch",
            exit=1,
            assets=True,
            passed=False,
            checks=[CODE + ".touch"],
            failure=MORE + ".start",
        )
        check_labels(r, IDS, out, 2)
        self.assertFalse(out[CODE]["browser"])
        self.assertEqual(out[MORE]["stop"], {2})
        complete = dict(r, passed=True, exit=0, failure=None)
        check_labels(complete, IDS, out, 3)
        self.assertEqual(out[CODE]["browser"], {3})
        for bad in ({"assets": False}, {"checks": [MORE + ".blocked"]}, {"checks": []}, {"exit": 1}):
            with self.assertRaises(ValueError):
                check_labels({**complete, **bad}, IDS, out, 4)

    def test_retired_rows_and_multiple_owners_are_not_added_to_denominator(self):
        b = catalogue()
        b[CODE]["browser"].add(2)
        b["W19-523"]["browser"].add(3)
        definitions = [
            {"W": CODE, "替换终点": "—"},
            {"W": MORE, "替换终点": "—"},
            {"W": "W19-523", "替换终点": "W19-522"},
        ]
        fs = [
            {"F": "F11-001", "生效W": CODE + "|" + MORE, "主责操作": "H001"},
            {"F": "F11-002", "生效W": CODE, "主责操作": "—"},
            {"F": "F11-003", "生效W": "—", "主责操作": "—"},
        ]
        w, f = business_tables(fs, definitions, [], b, catalogue())
        self.assertEqual(Counter(r[2] for r in w), {"转查后继": 1, "未测试": 1, "部分验证": 1})
        self.assertEqual([r[1:3] for r in f], [["2", "1"], ["1", "1"], ["0", "0"]])


if __name__ == "__main__":
    unittest.main()
