"""Offline consistency checks for the public, per-candidate FE13 index."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fe11_snapshot import encoded
import fe13_evidence as evidence
import fe13_observations as review
from pair_evidence import ASSETS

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
            selected = evidence.expected_suites(group)
            web = {engine: dict.fromkeys(evidence.LEVELS, 0) for engine in evidence.CORES}
            for engine in evidence.CORES:
                if group == "A":
                    web[engine]["直接" if engine == "node" else "未测"] = 1
                    web[engine]["未测"] += 1
                else:
                    web[engine]["间接" if engine == "node" else "直接"] = 1
                    web[engine]["间接" if engine == "webkit" else "未测"] += 1
            groups[group] = dict(
                source=material,
                browser=web,
                manifestDigest="3" * 64,
                runStates={
                    "complete": 6 + sum(map(len, selected.values())),
                    **({"skipped": 1} if group == "B" else {}),
                },
                suiteSelections=selected,
                historyFiles=dict.fromkeys(evidence.ENGINES, 215),
            )
        service_groups = {}
        for group, entry in groups.items():
            coverage = {}
            for mode in review.SETS:
                n = len(review.catalog(group, mode))
                coverage[mode] = dict(expected=n, present=n, missing=0)
            total = sum(c["present"] for c in coverage.values())
            retries = int(group == "B")
            labels = {"browser": 1} if retries else {}
            service_groups[group] = dict(
                **{k: entry["source"][k] for k in ("frontend", "tree", *ASSETS)},
                runs=len(review.SETS) + retries,
                distinctW=labels.copy(),
                coverage=coverage,
                counts=dict(
                    observed=total,
                    failed=retries,
                    failedLatest=0,
                    repeatedJobs=retries,
                    rerunAfterFailure=retries,
                ),
                latest=dict(
                    counts=dict(observed=total, failed=0, browserChecks=1, serviceChecks=0, pythonChecks=0),
                    failureKinds={},
                    distinctW=labels,
                ),
            )
        totals = {g: v["latest"]["counts"]["observed"] for g, v in service_groups.items()}
        versions = dict(chromium="158.0.8127.18", firefox="159.0", webkit="27.2")
        contract = {
            key: groups["A"]["source"][key] for key in ("backend", "backendTree", "matrix", "matrixSha256")
        }
        self.summary = dict(
            checkout=COMMIT,
            groups=groups,
            engines=evidence.CORES,
            retired={OLD: [W2, W1]},
            runtimeVersions=dict(webNode="v22.23.5", pythonBrowsers=versions),
            services=dict(
                **contract,
                review=evidence.services.REVIEW,
                checkout=COMMIT,
                versions=versions.copy(),
                groups=service_groups,
                pairs={
                    "assertions/assertions": totals["B"],
                    "counterexample/absent": totals["A"] - totals["B"],
                },
                required=list(review.SETS),
                exit=1,
            ),
            replay=dict(
                **contract,
                review=evidence.history.NOTICE,
                archives=evidence.history.ARCHIVES,
                checkout=COMMIT,
                requireAll=True,
                pairs={"observed/observed": 2556},
                versions=versions.copy(),
                groups={
                    k: dict(
                        source=g["source"],
                        runs=1,
                        distinctW={"negative-label": 1} if k == "A" else {},
                        expected=2556,
                        present=2556,
                        missing=0,
                        retryJobs=0,
                        counts=dict(observed=2556, failedLatest=0),
                        latest=dict(
                            counts=dict(
                                observed=2556, failed=0, browserChecks=1, serviceChecks=0, pythonChecks=0
                            ),
                            failureKinds={},
                            distinctW={"negative-label": 1} if k == "A" else {},
                        ),
                    )
                    for k, g in groups.items()
                },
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

    def test_private_notes_do_not_belong_in_the_public_summary(self):
        for value in (self.summary, self.summary["groups"]["A"], self.summary["groups"]["B"]):
            with patch.dict(value, extra="fixture"), self.assertRaisesRegex(ValueError, "summary fields"):
                self.load()

    def test_summary_rejects_free_text_and_hidden_diagnostic_names_at_all_depths(self):
        for channel in ("services", "replay"):
            audit = self.summary[channel]
            group = audit["groups"]["B"]
            latest = group["latest"]
            for target in (
                audit,
                group,
                latest,
                group["counts"],
                group["distinctW"],
                latest["counts"],
                self.summary["groups"]["B"]["source"],
            ):
                with (
                    self.subTest(channel=channel),
                    patch.dict(target, privateField=1),
                    self.assertRaises(ValueError),
                ):
                    self.load()
            with patch.dict(audit, review="internal note"), self.assertRaises(ValueError):
                self.load()
            with patch.dict(latest["failureKinds"], timeout=0), self.assertRaises(ValueError):
                self.load()
            with patch.dict(latest["failureKinds"], unregistered=0), self.assertRaises(ValueError):
                self.load()

    def test_python_summary_contract_is_required_even_when_both_groups_match(self):
        for channel in ("services", "replay"):
            audit = self.summary[channel]
            for key in ("backend", "backendTree", "matrix", "matrixSha256"):
                with self.subTest(channel=channel, key=key), patch.dict(audit):
                    audit[key] = "0" * len(audit[key])
                    with self.assertRaisesRegex(ValueError, "Python audit contract"):
                        self.load()
                    del audit[key]
                    with self.assertRaisesRegex(ValueError, "Python audit contract"):
                        self.load()

    def test_shared_service_fields_cannot_replace_the_group_build(self):
        audit = self.summary["services"]
        batch = audit["groups"]["B"]
        for key in (
            "frontend",
            "tree",
            "publicFiles",
            "compressedFiles",
            "manifestSha256",
            "compressedSha256",
        ):
            with self.subTest(key=key), patch.dict(batch), patch.dict(audit):
                audit[key] = batch.pop(key)
                with self.assertRaisesRegex(ValueError, "Mixed A/B build evidence"):
                    self.load()
        with patch.dict(batch, backend="0" * 40):
            with self.assertRaisesRegex(ValueError, "Mixed A/B build evidence"):
                self.load()

    def test_replay_archive_must_match_the_pinned_oracle(self):
        audit = self.summary["replay"]
        for value in ({}, "", "0" * 64):
            with self.subTest(archives=value), patch.dict(audit, archives=value):
                with self.assertRaisesRegex(ValueError, "replay archives"):
                    self.load()
        del audit["archives"]
        with self.assertRaisesRegex(ValueError, "replay archives"):
            self.load()

    def test_python_run_count_is_bounded_by_modes_and_nonempty_attempts(self):
        for channel in ("services", "replay"):
            for group, batch in self.summary[channel]["groups"].items():
                counts = batch["counts"]
                attempts = counts["observed"] + counts.get("failed", 0)
                minimum = len(review.SETS) if channel == "services" else 1
                for value in (True, float(minimum), -1, minimum - 1, attempts + 1):
                    with (
                        self.subTest(channel=channel, group=group, runs=value),
                        patch.dict(batch, runs=value),
                    ):
                        with self.assertRaisesRegex(ValueError, "Python run count"):
                            self.load()
                with patch.dict(batch):
                    del batch["runs"]
                    with self.assertRaisesRegex(ValueError, "Python run count"):
                        self.load()
                with patch.dict(batch, runs=attempts):
                    self.assertEqual(self.load()[0]["exit"], 1)

    def test_repeated_jobs_require_additional_runs_even_after_recovery(self):
        services = self.summary["services"]["groups"]["B"]
        with patch.dict(services, runs=len(review.SETS)):
            with self.assertRaisesRegex(ValueError, "Python run count"):
                self.load()
        replay = self.summary["replay"]
        batch = replay["groups"]["B"]
        replay["exit"] = 1
        batch["counts"].update(failed=2, repeatedJobs=1, rerunAfterFailure=1)
        batch["runs"] = 2
        with self.assertRaisesRegex(ValueError, "Python run count"):
            self.load()
        batch["runs"] = 3
        self.assertEqual(self.load()[0]["exit"], 1)

    def test_all_ids_cannot_mask_a_partial_selection(self):
        cases = [
            (self.summary["replay"]["groups"]["A"], "present", 2555),
            (self.summary["replay"]["groups"]["A"], "missing", []),
            (self.summary["replay"]["groups"]["A"], "retryJobs", False),
            (self.summary["groups"]["B"]["historyFiles"], "firefox", 215.0),
            (self.summary["services"]["groups"]["B"]["coverage"]["retention"], "missing", False),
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

    def test_retry_and_text_or_case_context_need_labels_on_the_same_runtime(self):
        for channel, labels in (
            ("services", {"retried": "F"}),
            ("services", {"browser": "C", "case/gap": "F"}),
            ("replay", {"retried": "C", "assertion": "F"}),
            ("replay", {"controlled-text": "C", "qualified": "W"}),
            ("replay", {"qualified": "CF", "negative-text": "C"}),
        ):
            with self.subTest(labels=labels), self.assertRaises(ValueError):
                review.decode(labels, channel)
        review.decode({"negative-label": "CW", "trigger-text": "C", "retried": "W"}, "replay")
        review.decode({"native": "C", "case/gap": "C"}, "services")

    def test_full_green_and_nonzero_skipped_or_failed_runs_still_load(self):
        # Change the fixture to a clean first observation, using the same selection.
        del self.records[0]["B"]["services"]["retried"]
        self.records[1]["B"]["web"] = {"未测": "CFWN"}
        group = self.summary["groups"]["B"]
        del group["runStates"]["skipped"]
        group["browser"]["webkit"].update({"间接": 0, "未测": 1})
        data = b"".join(map(encoded, self.records))
        (self.folder / "observations.jsonl").write_bytes(data)
        self.summary.update(
            indexSha256=sha256(data).hexdigest(), distinct=review.projection(ROWS, self.records), exit=0
        )
        services = self.summary["services"]
        services["groups"]["B"]["counts"].update(failed=0, repeatedJobs=0, rerunAfterFailure=0)
        services["exit"] = 0
        self.assertEqual(self.load()[0]["exit"], 0)
        self.summary["exit"] = 1
        for state in ("skipped", "failed"):
            with self.subTest(state=state), patch.dict(self.summary["groups"]["B"]["runStates"], {state: 1}):
                self.assertEqual(self.load()[0]["exit"], 1)
        replay = self.summary["replay"]
        batch = replay["groups"]["B"]
        batch["counts"].update(observed=2555, failed=1, failedLatest=1)
        batch["latest"]["counts"].update(observed=2555, failed=1)
        batch["latest"]["failureKinds"] = {"no-report": 1}
        replay["pairs"] = {"observed/observed": 2555, "observed/failed": 1}
        batch["retryJobs"] = replay["exit"] = 1
        self.assertEqual(self.load()[0]["exit"], 1)
        self.summary["exit"] = replay["exit"] = 0
        with self.assertRaisesRegex(ValueError, "Python run exit"):
            self.load()

    def test_source_counts_and_versions_are_checked_beyond_the_inner_index(self):
        group = self.summary["groups"]["A"]
        audit = self.summary["replay"]["groups"]["A"]
        for target, key, value in (
            (group, "runStates", {"complete": 0}),
            (group, "runStates", {"complete": 1}),
            (group, "runStates", {"complete": True}),
            (group, "runStates", {"complete": 64, "skipped": -1}),
            (group, "runStates", {"complete": 64, "unknown": 1}),
            (group, "manifestDigest", "not-a-digest"),
            (group["browser"]["node"], "直接", 0),
            (audit["counts"], "failed", 1),
            (audit["counts"], "failedLatest", 1),
            (audit["counts"], "invalidRuns", 1),
            (audit["latest"], "distinctW", {}),
            (audit["latest"], "failureKinds", {"timeout": 1}),
            (self.summary["replay"], "pairs", {"observed/failed": 2556}),
            (self.summary["replay"], "pairs", {"observed/unknown": 2556}),
            (self.summary["services"], "exit", 0),
            (self.summary["groups"]["B"], "runStates", {"complete": 70}),
            (audit["latest"]["counts"], "observed", 2555),
            (self.summary["replay"]["versions"], "firefox", "160.0"),
            (self.summary["runtimeVersions"], "webNode", "unknown"),
            (self.summary["runtimeVersions"], "pythonBrowsers", {}),
            (self.summary["services"]["groups"]["B"]["counts"], "rerunAfterFailure", 0),
        ):
            with (
                self.subTest(key=key, value=value),
                patch.dict(target, {key: value}),
                self.assertRaises(ValueError),
            ):
                self.load()

    def test_replay_qualified_and_plain_observations_share_one_original_label(self):
        flags = {"qualified": "CF", "assertion": "F", "negative-text": "CF"}
        self.records[0]["A"]["replay"] = flags
        data = b"".join(map(encoded, self.records))
        (self.folder / "observations.jsonl").write_bytes(data)
        self.summary.update(
            indexSha256=sha256(data).hexdigest(), distinct=review.projection(ROWS, self.records)
        )
        self.summary["replay"]["groups"]["A"]["latest"]["distinctW"] = {"assertion": 1}
        with self.assertRaisesRegex(ValueError, "cumulative Python"):
            self.load()
        self.summary["replay"]["groups"]["A"]["distinctW"] = {"assertion": 1}
        self.assertEqual(self.load()[0]["exit"], 1)

    def test_order_and_derived_traces_cannot_supply_direct_browser_observations(self):
        self.records[1]["B"]["replay"] = {"order-trace": "CF", "derived": "W", "python-check": "C"}
        counts = review.projection(ROWS, self.records)["B"]
        self.assertEqual(counts["webDirect"]["interactions"], 1)
        self.assertEqual(counts["anyPythonLabel"]["interactions"], 2)
        for label in ("python-check", "derived", "order-trace"):
            self.assertEqual(counts["replay/" + label]["interactions"], 1)
