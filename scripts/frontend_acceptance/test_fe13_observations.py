"""Offline consistency checks for the public, per-candidate FE13 index."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fe11_snapshot import encoded
import fe13_evidence as evidence
import fe13_observations as review

W1, W2, OLD = "W01-001", "W01-002", "W01-003"
COMMIT = "a" * 40
ROWS = {
    W1: {"id": W1, "stage": "FE13.10"},
    W2: {"id": W2, "stage": "FE13.10"},
    OLD: {"id": OLD, "successors": [W2, W1]},
    "F01-001": {"id": "F01-001", "activeW": [W1, W2]},
    "F01-002": {"id": "F01-002", "activeW": []},
}


def source(commit, web):
    return dict(
        checkout=commit,
        group="A" if web == "origin" else "B",
        backend="b" * 40,
        backendTree="c" * 40,
        matrix="d" * 40,
        matrixSha256="e" * 64,
        frontend="b" * 40 if web == "origin" else commit,
        tree=("f" if web == "origin" else "a") * 40,
    )


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(review, "inputs", side_effect=source))
        empty = {"web": {"未测": "CFWN"}}
        self.records = [
            {
                "id": W1,
                "A": {"web": {"直接": "N", "未测": "CFW"}, "replay": {"negative-label": "C"}},
                "B": {"web": {"直接": "CFW", "间接": "N"}, "services": {"browser": "C", "retried": "C"}},
            },
            {"id": W2, "A": empty, "B": {"web": {"ineligibleOnly": "W", "未测": "CFN"}}},
        ]
        groups = {}
        for group, web in (("A", "origin"), ("B", "rust")):
            material = source(COMMIT, web) | dict(
                manifestSha256="1" * 64,
                compressedSha256="2" * 64,
                publicFiles=3,
                compressedFiles={"br": 2, "gzip": 2},
            )
            groups[group] = dict(
                source=material,
                runStates={"complete": 1},
                suiteSelections=evidence.expected_suites(group),
                historyFiles=dict.fromkeys(evidence.ENGINES, 215),
            )
        service_groups = {}
        for group, entry in groups.items():
            coverage = {}
            for mode in review.SETS:
                n = len(review.catalog(group, mode))
                coverage[mode] = dict(expected=n, present=n, missing=0)
            service_groups[group] = dict(entry["source"], coverage=coverage)
        self.summary = dict(
            checkout=COMMIT,
            groups=groups,
            engines=evidence.CORES,
            retired={OLD: [W2, W1]},
            services=dict(checkout=COMMIT, groups=service_groups, required=list(review.SETS), exit=1),
            replay=dict(
                checkout=COMMIT,
                requireAll=True,
                groups={k: dict(g, expected=2556, present=2556, missing=0) for k, g in groups.items()},
                exit=0,
            ),
            distinct=review.projection(ROWS, self.records),
            exit=1,
        )
        data = b"".join(map(encoded, self.records))
        (self.folder / "observations.jsonl").write_bytes(data)
        self.summary["indexSha256"] = sha256(data).hexdigest()

    def load(self, commit=COMMIT):
        (self.folder / "summary.json").write_bytes(encoded(self.summary))
        return review.load(self.folder, commit, ROWS)

    def test_features_and_successors_preserve_order_without_ascribing_passes(self):
        info, counts, records = self.load()
        self.assertEqual(info["exit"], 1)
        self.assertEqual(review.related(ROWS["F01-001"], records), self.records)
        self.assertEqual(review.related(ROWS["F01-002"], records), [])
        self.assertEqual(review.related(ROWS[OLD], records), self.records[::-1])
        self.assertEqual(review.related(ROWS[W1], records), self.records[:1])
        self.assertEqual(counts["A"]["nodeDirect"]["interactions"], 1)
        self.assertEqual(counts["A"]["webDirect"]["interactions"], 0)
        self.assertEqual(counts["B"]["webThree"]["features"], dict(all=0, some=1, none=0, withoutW=1))
        self.assertEqual(counts["B"]["noObservation"]["interactions"], 1)
        self.assertEqual(counts["B"]["services/retried"]["interactions"], 1)

    def test_candidate_and_each_frontend_are_pinned(self):
        with self.assertRaisesRegex(ValueError, "candidate"):
            self.load("c" * 40)
        self.summary["groups"]["B"]["source"]["frontend"] = "b" * 40
        with self.assertRaisesRegex(ValueError, "source"):
            self.load()

    def test_wrong_python_build_or_omitting_a_failed_run_is_rejected(self):
        material = self.summary["services"]["groups"]
        original = material["B"]
        material["B"] = original | {"compressedSha256": "0" * 64}
        with self.assertRaisesRegex(ValueError, "Mixed A/B"):
            self.load()
        material["B"] = original
        self.summary["exit"] = 0
        with self.assertRaisesRegex(ValueError, "run exit"):
            self.load()

    def test_asset_counts_and_replay_group_cannot_be_swapped_under_the_same_hash(self):
        replay = self.summary["replay"]["groups"]["A"]
        original = replay["source"]
        replay["source"] = original | {"group": "B"}
        with self.assertRaisesRegex(ValueError, "replay evidence"):
            self.load()
        replay["source"] = original
        services = self.summary["services"]["groups"]
        services["B"] = services["B"] | {"publicFiles": 8}
        with self.assertRaisesRegex(ValueError, "build evidence"):
            self.load()

    def test_all_ids_cannot_mask_a_partial_selection(self):
        cases = [
            (self.summary["replay"]["groups"]["A"], "present", 2555),
            (self.summary["groups"]["A"], "suiteSelections", {}),
            (self.summary["groups"]["B"]["historyFiles"], "firefox", 214),
            (self.summary["services"], "required", ["standard"]),
            (self.summary["services"]["groups"]["B"]["coverage"]["retention"], "missing", 1),
        ]
        for record, field, partial in cases:
            with self.subTest(field=field), patch.dict(record, {field: partial}):
                with self.assertRaisesRegex(ValueError, "Partial"):
                    self.load()

    def test_replaced_id_and_duplicate_or_partial_observations_are_rejected(self):
        one, two = self.records
        for rows in ([one, two | {"id": OLD}], [one, one], [two, one], [one], [one, two | {"C": {}}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                review.projection(ROWS, rows)
        self.summary["retired"][OLD].pop()
        with self.assertRaisesRegex(ValueError, "successors"):
            self.load()

    def test_invalid_runtime_labels_are_rejected(self):
        for value in ("C", "Q", "CFWNC", "WW", "NCFW", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                review.decode({"直接": value}, "web")
        with self.assertRaises(ValueError):
            review.decode({"直接": "CFWN", "未测": "N"}, "web")
        with self.assertRaises(ValueError):
            review.decode({"已通过": "CFWN"}, "web")
        with self.assertRaises(ValueError):
            review.decode({"native": "N"}, "services")
        with self.assertRaises(ValueError):
            review.decode({"python-check": "CFW"}, "services")
        with self.assertRaises(ValueError):
            review.decode({"browser": "CFW"}, "replay")

    def test_changed_index_or_inconsistent_counts_are_rejected(self):
        self.summary["distinct"]["B"]["webThree"]["interactions"] += 1
        with self.assertRaisesRegex(ValueError, "counts"):
            self.load()
        with (self.folder / "observations.jsonl").open("ab") as file:
            file.write(b"\n")
        with self.assertRaisesRegex(ValueError, "index"):
            self.load()

    def test_order_and_derived_traces_cannot_supply_direct_browser_observations(self):
        self.records[1]["B"]["replay"] = {"order-trace": "CF", "derived": "W", "python-check": "C"}
        counts = review.projection(ROWS, self.records)["B"]
        self.assertEqual(counts["webDirect"]["interactions"], 1)
        self.assertEqual(counts["anyPythonLabel"]["interactions"], 2)
        for label in ("python-check", "derived", "order-trace"):
            self.assertEqual(counts["replay/" + label]["interactions"], 1)
