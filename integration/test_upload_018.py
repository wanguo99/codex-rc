"""Protect 018 attachment evidence from partial UI runs and stale/duplicate wire receipts."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from batch import FE, ROOT
from candidate_controls import bound
from prepare_matrix import extract
from removal_recheck import REQUIRED
import replay_trace
from scripts.build.common import digest
import upload_018 as driver
import upload_018_console as diagnostic
import upload_018_paths as paths
import upload_018_paths_results as path_results
import upload_018_results as results


def sample(group="A", touch=False, retry=201):
    rect = dict(width=390, height=844) if touch else dict(width=1360, height=840)
    checks = ["FE11.uploads.drift" if group in "CD" else "FE6.3.directory.changed", *REQUIRED]
    checks.extend(f"extra-{i}" for i in range(84 - len(checks)))
    row = dict(group=group, view="touch" if touch else "desktop", case="uploads", passed=True, checks=checks)
    report = dict(
        checks=[dict(viewport=rect, input="touch" if touch else "mouse") for _ in range(83)],
        attachment=dict(
            requested=11,
            chosen=11,
            selected=[0, 1, 2, 0, 1, 0],
            errors=[],
            cancelled=True,
            uploads=9,
            retry=retry,
            layout=[dict(rect, overflow=0, onScreen=True)] * 2,
        ),
        landing=dict(
            saved=retry,
            starts=1,
            steers=0,
            interrupts=0,
            exact=4,
            protected=True,
            moved=0,
            temporary=0,
            verified=True,
        ),
    )
    return row, report


def traffic(statuses):
    events = []
    for n, (route, status) in enumerate(statuses, start=1):
        events.append([n, 1, "request", n, route])
        if status != "pending":
            events.append([n, 1, "failed", n] if status == "failed" else [n, 1, "response", n, status])
    return events


class Upload018(unittest.TestCase):
    def test_private_install_preserves_pins_and_changed_sources_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory).resolve()
            folder = target / "scripts/frontend_acceptance"
            extract(ROOT, driver.fixed()[FE], target, ("scripts/frontend_acceptance",))
            (target / ".git").touch()
            with self.assertRaisesRegex(ValueError, "separate"):
                driver.install(target, ["clients", "uploads"], "A")
            (target / ".git").unlink()
            driver.install(target, ["clients", *driver.SCENARIOS], "B")
            install = bound(replay_trace.install, REGISTRY=driver.REGISTRY_EXPORT)
            self.assertTrue(install(target, ROOT / "docs/product-inventory/contracts/web.jsonl"))
            self.assertEqual(digest(folder / "registry_fixture.mjs"), results.REGISTRY)
            self.assertEqual(digest(Path(driver.__file__)), results.RUNNER)
            for script in ("registry_fixture", "attachment_pair", "project_upload_pair", "upload_018_probe"):
                subprocess.run(["node", "--check", folder / f"{script}.mjs"], check=True)
            with self.assertRaisesRegex(ValueError, "changed FE11"):
                driver.attachments(folder)

    def test_switch_selection_native_landing_and_layout_are_required(self):
        for group in "ABCD":
            for touch in (False, True):
                row, report = sample(group, touch, 409 if touch else 201)
                self.assertTrue(driver.assess(row, report))
                self.assertEqual(results.details(report), {k: report[k] for k in ("landing", "attachment")})
                for key, changes in {
                    "attachment": dict(
                        selected=[0, 1, 0],
                        chosen=10,
                        errors=[{"kind": "load"}],
                        layout=[],
                        cancelled=False,
                        uploads=10,
                        retry=422,
                    ),
                    "landing": dict(
                        saved=0,
                        verified=False,
                        starts=2,
                        steers=1,
                        exact=3,
                        protected=False,
                        moved=1,
                        temporary=1,
                    ),
                }.items():
                    for field, value in changes.items():
                        copy = deepcopy(report)
                        copy[key][field] = value
                        self.assertFalse(driver.assess(row, copy), (key, field))
                self.assertFalse(driver.assess(dict(row, passed=False), report))
                row["checks"].remove("W16-092.png")
                row["checks"].append("unrelated")
                self.assertFalse(driver.assess(row, report))

    def test_wire_evidence_distinguishes_cancellation_expiry_and_duplicate_writes(self):
        files = [("H101", status) for status in (422, 201, 201, 409, 201, 201, 409, "failed", 409)]
        for case, requests in {
            "uploads": [*files, ("H096", 200)],
            "live-enter": [("H101", 201), ("H096", 200)],
            "denied-button": [("H101", 201)],
            "settled-upload": [("H101", 401)],
            "settled-control": [("H086", 401)],
        }.items():
            row = dict(case=case, passed=True, attachment=dict(retry=409))
            row["trace"] = [
                [n, route, mark] for n, (route, status) in enumerate(requests) for mark in (None, status)
            ]
            self.assertEqual(results.wire(traffic(requests), row)["http"], traffic(requests))
            with self.assertRaisesRegex(ValueError, "Transport|disagree"):
                results.wire(traffic([*requests, ("H096", 200)]), row)
            if case == "uploads":
                for status in ("pending", 201, 409):
                    with self.assertRaisesRegex(ValueError, "Transport"):
                        results.wire(traffic([*files[:7], ("H101", status), *requests[8:]]), row)

    def test_inflight_response_cannot_substitute_for_action(self):
        trace = [[0, "H086", None], [0, "H086", 200]]
        events = [[1, 1, "request", 1, "H086"], [2, 1, "request", 2, "H086"], [3, 1, "response", 1, 200]]
        with self.assertRaisesRegex(ValueError, "disagree"):
            results.correlate(trace, events)
        results.correlate(trace, [*events, [4, 1, "response", 2, 200]])

    def test_error_diagnostics_reject_details_outside_allowlist(self):
        _, report = sample()
        error = dict(kind="load", after=81, ms=2300, afterImage=True)
        report["attachment"]["errors"].append(error)
        self.assertEqual(results.details(report)["attachment"]["errors"], [error])
        error["unapproved"] = "console body"
        with self.assertRaisesRegex(ValueError, "Unexpected observation"):
            results.details(report)
        with self.assertRaises(ValueError):
            results.wire([[1, 1, "pageerror", "exception"]], dict(case="uploads", passed=False))

    def test_console_classification_discards_url_and_body_and_binds_event(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "private").mkdir()
            trace = folder / "private/B-denied-enter-chromium-touch.trace"
            script = folder / "recorder.mjs"
            script.write_bytes(Path(replay_trace.__file__).with_suffix(".mjs").read_bytes())
            (folder / "replay_routes.mjs").write_text("export const routes = []")
            diagnostic.extend(script)
            with script.open("a") as stream:
                stream.write("""
import { EventEmitter } from 'node:events'
const page = new EventEmitter()
watch(page, 'https://fixture.invalid')
page.emit('console', {type: () => 'error', text: () => 'secret status of 401',
    location: () => ({ url: 'https://fixture.invalid/api/v2/private' })})
""")
            subprocess.run(["node", script], check=True, env=os.environ | {"RC_TRACE_PATH": str(trace)})
            row = dict(
                group="B", case="denied-enter", engine="chromium", view="touch", traceSha256=digest(trace)
            )
            self.assertEqual(diagnostic.diagnose(folder, row)["console"][0][2:], ["api", "status401"])
            trace.with_suffix(".trace.console").write_text("[]")
            with self.assertRaisesRegex(ValueError, "mismatch"):
                diagnostic.diagnose(folder, row)

    def test_failed_attempt_never_loads_regular_results(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            run = dict(
                state="failed",
                phase="complete",
                runner="a" * 64,
                groups={"A": dict(trace=True, registry=results.REGISTRY)},
                tools={"replay.py": "a" * 64, "upload_018.py": results.RUNNER},
            )
            failed = folder / "base-results.jsonl"
            failed.write_text(json.dumps({"passed": False}))
            self.assertEqual(results.ledger(folder, run), [{"passed": False}])
            (folder / "results.jsonl").write_text(json.dumps({"passed": True}))
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                results.ledger(folder, run)
            failed.unlink()
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                results.ledger(folder, run)
            run["tools"]["upload_018.py"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "driver"):
                results.ledger(folder, run)


class Directory018(unittest.TestCase):
    def receipt(self):
        page = dict(
            group="B",
            case="stable",
            attempts=2,
            statuses=[201, 201],
            exactReceipts=2,
            draft=True,
            transport=dict(
                sequence=["old", "old", "post", "old", "post"],
                controls=[[0, "change", True, 0, 1], [1, "after", False, 0, 1], [3, "after", False, 1, 1]],
                sentSizes=[15, 16],
                sameScope=True,
                held=0,
                released=0,
            ),
        )
        host = dict(
            group="B",
            case="stable",
            verified=True,
            resumes=1,
            original=2,
            originalExact=2,
            changed=0,
            changedExact=0,
            steps=2,
            previousReads=2,
            currentReads=0,
            pendingReads=0,
            errors=0,
            threadStarts=0,
            starts=0,
            steers=0,
            interrupts=0,
            answers=0,
        )
        report = dict(
            engine="chromium",
            backend="python",
            browserVersion="158.0",
            publicFiles=5,
            checks=[
                dict(
                    viewport={"width": 1360, "height": 840},
                    input="mouse",
                    id=check,
                    scope=page if n == 0 else "detail",
                )
                for n, check in enumerate(
                    (
                        "INT.destination.original",
                        "INT.destination.picker",
                        "INT.destination.receipt",
                        "INT.destination.draft",
                        "INT.destination.finish",
                        "FE3.account.scope",
                    )
                )
            ],
        )
        return host, report

    def observation(self, host, report):
        lines = [json.dumps(report).encode(), b"DESTINATION " + json.dumps(host).encode()]
        return paths.readout(
            ("B", "stable", "chromium", "desktop"),
            0,
            lines,
            {"publicFiles": 5},
            {"run": "test", "frontendFiles": 5},
        )

    def test_missing_fresh_read_or_wrong_directory_blocks_release(self):
        host, report = self.receipt()
        self.assertTrue(self.observation(host, report)["passed"])
        for control in (
            [3, "change", True, 1, 1],
            [3, "after", False, 0, 1],
            [3, "before", False, 1, 1],
            [3, "after", False, 1, 0],
        ):
            stale = deepcopy(report)
            stale["checks"][0]["scope"]["transport"]["controls"][-1] = control
            row = self.observation(host, stale)
            self.assertTrue(row["basePassed"])
            self.assertFalse(row["passed"])
        moved = dict(host, original=1, originalExact=1, changed=1, changedExact=1)
        self.assertFalse(self.observation(moved, report)["passed"])
        self.assertFalse(self.observation(dict(host, starts=1), report)["passed"])
        report["checks"][0]["scope"]["private"] = "detail"
        with self.assertRaises(ValueError):
            self.observation(host, report)

    def test_reselect_must_start_a_read_for_second_selection(self):
        stream = dict(
            sequence=["old", "new", "new", "post"],
            controls=[[0, "change", False, 0, 1], [1, "after", False, 0, 1], [2, "change", False, 0, 2]],
        )
        self.assertTrue(paths.per_file("reselect", stream))
        stream["controls"][-1][-1] = 1
        self.assertFalse(paths.per_file("reselect", stream))

    def test_projected_directory_syntax(self):
        files = paths.fixtures()
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / paths.PAIR
            script.write_bytes(files[paths.PAIR])
            subprocess.run(["node", "--check", script], check=True)

    def test_recompute_directory_verdict_from_private_log(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            key = ("B", "stable", "chromium", "desktop")
            proof = {"run": "test", "frontendFiles": 5}
            host, report = self.receipt()
            host.update(original=1, originalExact=1, changed=1, changedExact=1)
            log = folder / ("-".join(key) + ".log")
            log.write_text(json.dumps(report) + "\nDESTINATION " + json.dumps(host) + "\n")
            row = self.observation(host, report)
            journal = paths.replay.Journal(folder, [key])
            journal.data.update(
                batch=paths.BATCH,
                groups={"B": proof},
                runner=digest(Path(paths.__file__)),
                fixtures={name: sha256(body).hexdigest() for name, body in paths.fixtures().items()},
            )
            journal.phase = "probe"
            journal.emit(key, "started")
            journal.emit(key, "extra-check-failed", elapsedMs=2000, logSha256=digest(log), exit=0)
            row.update(
                attempt=journal.run,
                state="extra-check-failed",
                elapsedMs=2000,
                logSha256=digest(log),
                clues=[],
            )
            (folder / "results.jsonl").write_text(json.dumps(row))
            journal.phase = "complete"
            journal.finish()
            with (
                patch.object(path_results, "context", return_value=[{"batch": paths.BATCH}]),
                patch.object(path_results, "certified", return_value=(proof, {"publicFiles": 5})),
            ):
                self.assertEqual(list(path_results.export(folder, [folder])), [row])
                (folder / "base-results.jsonl").write_text(json.dumps(dict(row, passed=True)))
                with self.assertRaisesRegex(ValueError, "Altered"):
                    list(path_results.export(folder, [folder]))
                log.write_text("")
                with self.assertRaisesRegex(ValueError, "Changed private"):
                    list(path_results.export(folder, [folder]))
