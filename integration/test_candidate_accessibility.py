"""Test the reviewed FE13 contracts and public common-driver receipts. No browser, clone or service."""

from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import candidate_accessibility as candidate
import candidate_accessibility_evidence as evidence
import candidate_accessibility_lab as runner
from batch import FE, ROOT, git
from candidate_accessibility_evidence import CANDIDATE, REVIEWED
from history_delta import FOLLOWUP, MAIN, PINS
from paired import ENGINES
from scripts.build.common import digest


def sample(group):
    spec = evidence.driver(group)
    return (
        spec["header"]
        + [
            json.dumps(
                dict(name=name, passes=1, incomplete=[dict(id="color-contrast", nodes=2)], violations=[])
            )
            for name in spec["surveys"]
        ]
        + ["Verified " + marker for marker in spec["markers"]]
    )


def published(label):
    base = f"{PINS}:docs/acceptance/{label}/"
    return (json.loads(git(ROOT, "show", base + "matrix.json")), git(ROOT, "show", base + "load.json"))


def trial(index, engine, code=0, lane="first"):
    name = f"fe-accessibility-sample{index}"
    return dict(name=name, engine=engine, code=code, lane=lane, receipt=sha256(name.encode()).hexdigest())


def status(group, row, output):
    return dict(
        suite="accessibility",
        run=row["name"],
        filtered=False,
        engine=row["engine"],
        exitCode=row["code"],
        state="failed" if row["code"] else "complete",
        args=["browser", "--suite", "accessibility", "--jobs", "1"],
        sha256=row["receipt"],
        logs={"output.log": sha256(output).hexdigest()},
        inputSha256="a" * 64,
        node="v22.23.5",
        seconds=2.0,
        assertionLines=3,
        eligible=not row["code"],
        surveys=len(evidence.driver(group)["surveys"]),
        markers=len(evidence.driver(group)["markers"]),
    )


class Semantics(unittest.TestCase):
    def test_versioned_markers_and_chromium_scope(self):
        evidence.reviewed(candidate.read_pins(ROOT / "integration/batches/010.json"))
        with self.assertRaises(ValueError):
            evidence.reviewed(REVIEWED | {FE: FOLLOWUP})
        for group, n, m in (("A", 10, 8), ("B", 13, 9)):
            lines = sample(group)
            for engine in ENGINES:
                result = evidence.parse(group, engine, "\n\n".join(lines), 0)
                self.assertEqual((len(result["surveys"]), len(result["markers"])), (n, m))
                self.assertEqual(result["surveys"][0]["incompleteNodes"], {"color-contrast": 2})
                self.assertEqual(
                    result["zoomSaveFocus"] == "completed", group == "B" and engine == "chromium"
                )
            for altered in (
                lines[1:],
                lines[:-1],
                lines + ["extra"],
                lines[:2] + lines[3:],
                sample("B" if group == "A" else "A"),
            ):
                with self.assertRaises(ValueError):
                    evidence.parse(group, "chromium", "\n".join(altered), 0)
        for key in REVIEWED:
            with self.assertRaises(ValueError):
                evidence.reviewed(REVIEWED | {key: "0" * 40})

    def test_malformed_and_unsafe_outputs(self):
        for field, value in (
            ("passes", True),
            ("passes", 0),
            ("name", "unexpected"),
            ("violations", [{}]),
            ("incomplete", [dict(id="color-contrast", nodes=False)]),
        ):
            lines = sample("B")
            lines[2] = json.dumps(json.loads(lines[2]) | {field: value})
            with self.assertRaises(ValueError):
                evidence.parse("B", "firefox", "\n".join(lines), 0)
        lines = sample("B")[:14]
        lines[2] = json.dumps(json.loads(lines[2]) | dict(incomplete=[dict(id="PRIVATE", nodes=3)]))
        lines.append("error in PRIVATE/tests/workspace-accessibility.mjs:103:22")
        result = evidence.parse("B", "chromium", "\n".join(lines), 1)
        self.assertEqual(result["stop"], "tests/workspace-accessibility.mjs:103")
        self.assertEqual(len(result["surveys"]), 12)
        self.assertEqual(result["markers"], [])
        self.assertEqual(result["zoomSaveFocus"], "unconfirmed")
        self.assertNotIn("PRIVATE", json.dumps(result))

    def test_published_common_does_not_use_a_script(self):
        for label in ("001", "007"):
            matrix, raw = published(label)
            rows = evidence.crossover(raw, matrix)
            self.assertEqual(len(rows), 6)
            for k, row in rows.items():
                self.assertEqual("retest" in row, k == ("A", "chromium"))
                self.assertEqual(row["first"]["surveys"], 12 if k == ("A", "chromium") else 13)
            self.assertEqual(rows["A", "chromium"]["retest"]["zoomSaveFocus"], "timeout")
            self.assertEqual(rows["B", "chromium"]["first"]["zoomSaveFocus"], "completed")
            self.assertEqual(rows["A", "webkit"]["first"]["zoomSaveFocus"], "chromium-only")
            with self.assertRaises(ValueError):
                evidence.reviewed({FE: matrix["branches"][FE]["commit"], "main": MAIN})
            self.assertTrue(all(v is None for v in evidence.crossover(None, matrix).values()))

    def test_common_requires_same_batch_web_scripts_and_retries(self):
        matrix, raw = published("007")
        with self.assertRaises(ValueError):
            evidence.crossover(published("001")[1], matrix)
        for key in ("web", "harness", "retest", "first", "script", "surveys", "warnings", "code"):
            data = json.loads(raw)
            a = data["first"]["A-accessible-chromium"]
            if key == "web":
                data["web"]["B"] = "b" * 64
            elif key == "harness":
                data[key] = CANDIDATE
            elif key == "retest":
                data[key].clear()
            elif key == "first":
                data[key].pop("B-accessible-webkit")
            elif key == "script":
                a["fixture"] = evidence.driver("A")["files"][evidence.DRIVER]
            elif key == "surveys":
                a["result"]["surveys"] = 13
            elif key == "warnings":
                a["result"]["incompleteNodes"]["private"] = 3
            else:
                a["exit"] = True
            with self.subTest(field=key), self.assertRaises(ValueError):
                evidence.crossover(json.dumps(data).encode(), matrix)


class Records(unittest.TestCase):
    def test_replay_only_failed_engines_in_original_order(self):
        runs = []

        def launch(lab, engine, browsers, lane):
            failed = int(engine != "firefox" and lane == "first")
            runs.append(trial(len(runs), engine, failed, lane))
            return runs[-1]

        with TemporaryDirectory() as temp:
            root = Path(temp)
            lab = runner.Lab(root, root, root, root / "projection", {"group": "A"})
            with (
                patch.object(runner, "prepare"),
                patch.object(runner, "entries"),
                patch.object(runner, "launch", side_effect=launch),
                redirect_stdout(io.StringIO()),
            ):
                self.assertTrue(runner.execute(lab, root))
            saved = list(map(json.loads, (root / "attempts.jsonl").read_bytes().splitlines()))
            self.assertEqual(runs, saved)
            self.assertEqual([r["engine"] for r in runs], [*ENGINES, "chromium", "webkit"])
            self.assertEqual([r["code"] for r in runs], [1, 0, 1, 0, 0])

    def test_first_failure_stays_distinct_and_replay_binds_input(self):
        red = trial(0, "chromium", 1)
        output = "\n".join(sample("A")[:-1]).encode()
        old = status("A", red, output)
        record = candidate.public_attempt("A", old, red, output, None)
        self.assertEqual(record["state"], "failed")
        self.assertNotIn("fe-accessibility-", json.dumps(record))
        green = trial(3, "chromium", 0, "repeat")
        output = "\n".join(sample("A")).encode()
        later = status("A", green, output) | dict(replayOf=red["name"])
        result = candidate.public_attempt("A", later, green, output, old)
        self.assertEqual(result["replayOf"], record["runSha256"])
        for patch_ in (
            {"markers": 9},
            {"surveys": 13},
            {"logs": {"output.log": "0" * 64}},
            {"replayOf": "other"},
            {"inputSha256": "b" * 64},
            {"eligible": False},
        ):
            with self.assertRaises(ValueError):
                candidate.public_attempt("A", later | patch_, green, output, old)

    def test_private_journal_rejects_omissions_changes_and_overlays(self):
        with TemporaryDirectory() as temp:
            path = Path(temp).resolve()
            lab = runner.Lab(path, path, path, path / "projection", {"group": "A", "sha256": "e" * 64})
            rows = [trial(i, e, int(i == 1)) for i, e in enumerate(ENGINES)]
            rows.append(trial(3, "firefox", 0, "repeat"))
            for row in rows:
                folder = lab.local / row["name"]
                folder.mkdir(parents=True)
                for name in evidence.driver("A")["files"]:
                    file = folder / "run/frontend" / name
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_bytes(git(ROOT, "show", f"{CANDIDATE}:frontend/{name}"))
                meta = folder / "run.json"
                meta.write_text(
                    json.dumps(
                        dict(
                            exitCode=row["code"],
                            engine=row["engine"],
                            assets=lab.binding["sha256"],
                            suite="accessibility",
                            jobs=1,
                            files=[],
                            probes={},
                            cases={},
                            match=None,
                            owner=None,
                            priority=False,
                            engineOverride=False,
                        )
                    )
                )
                row["receipt"] = digest(meta)
            journal = path / "attempts.jsonl"

            def put(items):
                journal.write_text("".join(json.dumps(row) + "\n" for row in items))

            for bad in (rows[:3], rows[::-1], rows + [rows[-1]], rows[1:]):
                put(bad)
                with self.assertRaises(ValueError):
                    runner.attempts(lab)
            put(rows)
            self.assertEqual(runner.attempts(lab), rows)
            (folder / "run/frontend" / evidence.CONTROLS).write_text("changed")
            with self.assertRaisesRegex(ValueError, "driver"):
                runner.attempts(lab)

    def test_archive_requires_reviewed_full_pair_and_records_missing_crossover(self):
        matrix, raw = published("007")
        pins = dict(REVIEWED)
        for k, v in matrix["branches"].items():
            v["commit"] = pins[k]
        paths = {}
        for g in "AB":
            item = matrix["groups"][g]
            web = "frontend" if g == "A" else "rust-frontend"
            binding = dict(
                commit=CANDIDATE,
                main=MAIN,
                batch=matrix["batch"],
                group=g,
                web=matrix["sources"][web]["tree"],
                python=matrix["sources"]["backend"]["tree"],
                run=item["run"],
                sha256=item["frontendSha256"],
            )
            paths[g] = runner.Lab(None, None, None, None, binding)
        with patch.object(
            candidate,
            "collect",
            side_effect=lambda lab, c: dict(
                engines={
                    e: dict(first={"exit": 0}, commonBDriver=c[lab.binding["group"], e]) for e in ENGINES
                }
            ),
        ):
            result = candidate.archive(matrix, pins, paths, None)
            self.assertIsNone(result["commonFirstFailures"])
            self.assertEqual(result["int020"], "missing-common-driver")
            self.assertIsNone(result["profiles"]["A"]["engines"]["chromium"]["commonBDriver"])
            with self.assertRaises(ValueError):
                candidate.archive(matrix, pins, paths, raw)
            wrong = deepcopy(paths)
            wrong["B"].binding["run"] = "other"
            with self.assertRaises(ValueError):
                candidate.archive(matrix, pins, wrong, None)
            with self.assertRaises(ValueError):
                candidate.archive(matrix, pins, {"A": paths["A"]}, None)


if __name__ == "__main__":
    unittest.main()
