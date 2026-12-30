"""Offline failure histories: only catalog IDs, fixed categories and evidence digests may escape."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import fe13_failures as review
from fe13_failures import encoded, sha

W, PARTIAL = "W14-029", "W14-045"
SERVICE = "activity-earlier-default"
REPLAY = "account_links_pair-python-chromium"
PRIVATE = "not-for-release:/tmp/TITLE_AND_BODY"
ENGINE = "chromium"


def empty():
    return dict(
        runs=1, counts=dict(observed=1), latest=dict(failureKinds={}, counts=dict(observed=1, failed=0))
    )


class FailureIndexTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.records = {W: dict(id=W, A=dict(services=dict(retried="C", browser="C")), B={})}
        self.summary = dict(checkout="a" * 40, indexSha256=sha(encoded(self.records[W])))
        self.jobs = []
        self.details = {}
        self.batches = {}
        for channel in review.CHANNELS:
            self.summary[channel] = dict(exit=1, pairs={}, groups={"A": empty(), "B": empty()})
            self.details[channel] = []
            self.batches[channel] = {"A": [], "B": []}
        self.add("services", SERVICE, [["timeout", "assertions"], ["assertions", "exception"]])
        self.add("replay", REPLAY, [["observed"], ["no-report", "assertion"]])
        for channel in review.CHANNELS:
            self.jobs.extend(self.project(channel))

    def add(self, channel, name, sequences):
        replay = channel == "replay"
        task = {"job" if replay else "case": name, "engine": ENGINE}
        pair = dict(record="pair", **task)
        for group, states in zip("AB", sequences, strict=True):
            history = []
            for number, state in enumerate(states, 1):
                path = self.root / channel / group / str(number)
                path.mkdir(parents=True)
                self.batches[channel][group].append(path)
                snap = encoded(dict(group=group, run=number))
                results = encoded(dict(name=name, status=state, secret=PRIVATE))
                (path / "snapshot.json").write_bytes(snap)
                (path / "results.jsonl").write_bytes(results)
                self.details[channel].append(
                    dict(
                        record="run",
                        group=group,
                        run=number,
                        snapshotSha256=review.digest(review.decode(snap)) if replay else sha(snap),
                        resultsSha256=sha(results),
                    )
                )
                failed = state in review.FAILURES
                status = "failed" if failed else "observed"
                coords = dict(group=group, run=number, line=1, **task)
                report = dict(
                    title=PRIVATE,
                    checks=[
                        dict(id=PARTIAL + ".private", viewport=review.SCREENS["narrow"]),
                        dict(id=PRIVATE, viewport=review.SCREENS["desktop"]),
                    ],
                )
                raw = b"" if state == "no-report" else encoded(report)
                stem = name if replay else name + "-" + ENGINE
                (path / (stem + ".jsonl")).write_bytes(raw)
                (path / (stem + ".log")).write_bytes(PRIVATE.encode())
                item = dict(
                    record="attempt",
                    **coords,
                    status=status,
                    rawSha256=sha(raw),
                    logSha256=sha(PRIVATE.encode()),
                    stage=PRIVATE,
                )
                if failed:
                    item.update(failure=state, reason="capture")
                    if raw:
                        item["failedReports"] = [dict(stage=W + "." + PRIVATE), dict(stage="W00-999.private")]
                elif not replay:
                    item["condition"] = state
                self.details[channel].append(item)
                if not failed:
                    self.details[channel].append(
                        dict(
                            record="check" if replay else "W",
                            **coords,
                            **{"w" if replay else "id": W},
                            source=PRIVATE,
                        )
                    )
                history.append([number, 1, "failed" if failed else state])
            pair[group] = dict(latest=history[-1][-1], attempts=history)
            batch = self.summary[channel]["groups"][group]
            failed = sum(s in review.FAILURES for s in states)
            last = states[-1] in review.FAILURES
            batch.update(
                runs=len(states),
                counts=dict(
                    failed=failed,
                    observed=len(states) - failed,
                    repeatedJobs=int(len(states) > 1),
                    failedLatest=int(last),
                    rerunAfterFailure=int(failed and not last),
                ),
            )
            batch["latest"]["counts"] = dict(observed=int(not last), failed=int(last))
            if last:
                batch["latest"]["failureKinds"] = {states[-1]: 1}
        self.details[channel].append(pair)

    def project(self, channel):
        return review.project(channel, self.summary[channel], self.details[channel], self.batches[channel])

    def encode(self):
        return review.encode(encoded(self.summary), self.records, self.jobs)

    def test_first_and_latest_failures_are_preserved_without_printing_partial_content(self):
        data = self.encode()
        self.assertNotIn(PRIVATE.encode(), data)
        self.assertNotIn(b"/", data)
        header, rows = review.load(data, encoded(self.summary), self.records)
        self.assertEqual(len(rows), 3)
        counts = header["counts"]
        self.assertEqual(
            counts["replay"]["B"],
            dict(affected=1, failedFirst=1, failed=2, failedLatest=1, rerunAfterFailure=0),
        )
        self.assertEqual(counts["services"]["A"]["rerunAfterFailure"], 1)
        self.assertEqual(counts["services"]["B"]["failedFirst"], 0)
        self.assertEqual(counts["services"]["B"]["failedLatest"], 1)
        unavailable = rows[0]["attempts"][0]
        self.assertEqual(unavailable["viewports"], [])
        self.assertEqual(unavailable["failure"], "no-report")
        self.assertEqual(unavailable["reason"], "capture")
        self.assertIn(W, rows[1]["referenceW"])
        first, retry = rows[1]["attempts"]
        self.assertEqual(first["stageW"], [W])
        self.assertEqual(first["discardedW"], [PARTIAL])
        self.assertEqual(first["observedW"], [])
        self.assertEqual(first["viewports"], ["desktop", "narrow"])
        self.assertEqual(retry["observedW"], [W])

    def test_extra_keys_unknown_task_or_raw_text_cannot_be_published_even_after_rehash(self):
        job = self.jobs[0]
        item = job["attempts"][0]
        for target, key, value in (
            (job, "title", PRIVATE),
            (job, "task", "unregistered-default"),
            (job, "engine", "node"),
            (job, "referenceW", []),
            (item, "path", PRIVATE),
            (item, "failure", PRIVATE),
            (item, "failure", "earlier-oracle"),
            (item, "viewports", [PRIVATE]),
            (item, "stageW", [PRIVATE]),
            (item, "run", True),
            (item, "line", 0),
            (item, "observedW", [W]),
            (item, "rawSha256", PRIVATE),
            (self.jobs[-1]["attempts"][0], "reason", PRIVATE),
        ):
            with (
                self.subTest(key=key),
                patch.dict(target, {key: value}),
                self.assertRaises((ValueError, KeyError)),
            ):
                self.encode()

    def test_counts_retry_labels_and_history_cannot_be_reassigned(self):
        first, retry = self.jobs[0]["attempts"]
        for seq in ([retry], [first], [retry, first], [first, first, retry]):
            with (
                self.subTest(length=len(seq)),
                patch.dict(self.jobs[0], attempts=seq),
                self.assertRaises(ValueError),
            ):
                self.encode()
        with patch.dict(retry, observedW=[PARTIAL]), self.assertRaisesRegex(ValueError, "retries"):
            self.encode()
        self.jobs.append(deepcopy(self.jobs[0]))
        with self.assertRaises(ValueError):
            self.encode()

    def test_label_and_pair_cannot_disagree_with_the_published_attempts(self):
        retry = self.jobs[0]["attempts"][-1]
        for label in ("counterexample", "shutdown-control"):
            with (
                self.subTest(condition=label),
                patch.dict(retry, condition=label),
                self.assertRaisesRegex(ValueError, "service condition"),
            ):
                self.encode()
        with (
            patch.dict(self.summary["replay"]["pairs"], {"failed/failed": 1}),
            self.assertRaisesRegex(ValueError, "failed pairs"),
        ):
            self.encode()

    def test_attempts_are_limited_to_one_scope_and_possible_batch_sizes(self):
        a, b = (row["attempts"][0] for row in self.jobs[:2])
        for target, changes in (
            (a, dict(line=999999)),
            (a, dict(line=2)),  # One line is needed for each of two runs.
            (b, dict(receiptSha256=a["receiptSha256"])),
            (self.summary["services"]["groups"]["A"]["counts"], dict(repeatedJobs=0)),
        ):
            with self.subTest(changes=changes), patch.dict(target, changes), self.assertRaises(ValueError):
                self.encode()

    def test_observed_replay_is_bound_to_its_own_oracle_even_before_a_later_failure(self):
        job = self.jobs[-1]
        first = job["attempts"][0]
        item = {
            key: value
            for key, value in first.items()
            if key not in {"failure", "reason", "stageW", "discardedW"}
        }
        item.update(status="observed", rawSha256="a" * 64, observedW=job["referenceW"].copy())
        job["attempts"][0] = item
        self.summary["replay"]["groups"]["B"]["counts"].update(observed=1, failed=1)
        self.encode()
        self.assertNotEqual(item["observedW"], [W])
        with patch.dict(item, observedW=[W]), self.assertRaisesRegex(ValueError, "replay labels"):
            self.encode()

    def test_public_header_and_summary_are_bound_to_exact_bytes(self):
        data = self.encode()
        for damaged in (
            data + b"\n",
            data.replace(b'"failedFirst":1', b'"failedFirst":0', 1),
            data.replace(b'"group":"B"', b'"group":"B","group":"B"', 1),
        ):
            with self.assertRaises(ValueError):
                review.load(damaged, encoded(self.summary), self.records)
        with self.assertRaises(ValueError):
            review.load(data, encoded(self.summary) + b" ", self.records)
        self.summary["indexSha256"] = "f" * 64
        with self.assertRaises(ValueError):
            self.encode()

    def test_reordered_or_invalid_runs_and_changed_logs_are_rejected(self):
        batches = self.batches["services"]
        with patch.dict(batches, A=batches["A"][::-1]), self.assertRaisesRegex(ValueError, "Reordered"):
            self.project("services")
        with patch.dict(self.details["services"][0], invalid="truncated"), self.assertRaises(ValueError):
            self.project("services")
        (batches["A"][0] / (SERVICE + "-" + ENGINE + ".log")).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Changed private"):
            self.project("services")

    def test_failed_checks_or_stale_pair_never_supply_observations(self):
        details = self.details["services"]
        with patch.dict(details[-1]["A"], latest="failed"), self.assertRaisesRegex(ValueError, "Stale"):
            self.project("services")
        details.insert(2, dict(record="W", group="A", run=1, line=1, case=SERVICE, engine=ENGINE, id=W))
        with self.assertRaisesRegex(ValueError, "Unattributed"):
            self.project("services")

    def test_absent_service_requires_a_known_one_sided_probe(self):
        details = self.details["services"]
        pair = details[-1]
        # All common jobs must have both A and B, even when one group's worker failed.
        with patch.dict(pair, B=dict(latest="absent")), self.assertRaisesRegex(ValueError, "Missing attempt"):
            self.project("services")
        name = "report-early-end-default"
        for item in details:
            if item.get("case") == SERVICE:
                item["case"] = name
        for folder in self.batches["services"]["A"]:
            for suffix in (".log", ".jsonl"):
                (folder / (SERVICE + "-" + ENGINE + suffix)).rename(folder / (name + "-" + ENGINE + suffix))
        details[:] = [row for row in details if row.get("group") != "B"]
        self.batches["services"]["B"] = []
        self.summary["services"]["groups"]["B"]["runs"] = 0
        pair["B"] = dict(latest="absent")
        self.assertEqual([job["group"] for job in self.project("services")], ["A"])

    def test_empty_failure_selection_requires_zero_counts_and_no_retried_anchors(self):
        self.jobs = []
        with self.assertRaisesRegex(ValueError, "Different failures"):
            self.encode()
        for channel in review.CHANNELS:
            self.summary[channel].update(groups={"A": empty(), "B": empty()}, exit=0)
        with self.assertRaisesRegex(ValueError, "Different observed retries"):
            self.encode()
        del self.records[W]["A"]["services"]["retried"]
        self.summary["indexSha256"] = sha(encoded(self.records[W]))
        data = self.encode()
        self.assertEqual(len(data.splitlines()), 1)
        self.assertEqual(review.load(data, encoded(self.summary), self.records)[1], [])

    def test_unverified_reports_empty_receipts_and_extra_categories_are_rejected(self):
        job = self.jobs[-1]
        first, second = job["attempts"]
        with patch.dict(self.summary["replay"], exit=2), self.assertRaisesRegex(ValueError, "Invalid Python"):
            self.project("replay")
        for target, changes in (
            (first, dict(viewports=["desktop"])),
            (second, dict(rawSha256=sha(b""))),
            (second, dict(reason="service-error")),
            (second, dict(reason="earlier-oracle")),
            (second, dict(discardedW=[W, W])),
        ):
            with self.subTest(values=changes), patch.dict(target, changes), self.assertRaises(ValueError):
                self.encode()
        # The public header cannot hide a different terminal failure classification.
        with patch.dict(second, failure="timeout"), self.assertRaisesRegex(ValueError, "Different failures"):
            self.encode()
