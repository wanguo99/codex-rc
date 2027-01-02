"""Tests for preserving first results, operation counts and exact service bindings."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import transition_fixture as fixture
import transition_review as review


class TransitionEvidence(unittest.TestCase):
    def setUp(self):
        self.pins = review.read_pins(review.ROOT / "integration/batches/007.json")
        self.meta = dict(
            group="C",
            suite="answer_uncertain",
            frontendFiles=5,
            served=dict(
                publicFiles=3,
                compressedFiles=dict(br=1, gzip=1),
                manifestSha256="a" * 64,
                compressedSha256="b" * 64,
            ),
        )
        self.raw = dict(
            **self.meta["served"],
            engine="chromium",
            browserVersion=review.ENGINES["chromium"],
            backend="rust",
            checks=[dict(id=i) for i in review.answer_uncertain.CHECKS],
        )

    def log(self, raw=None, facts=None):
        return "\n".join(
            [json.dumps(self.raw if raw is None else raw)]
            + [
                "ANSWER " + json.dumps(x)
                for x in (review.answer_uncertain.NATIVE if facts is None else facts)
            ]
        )

    def test_checked_profiles(self):
        for suite, n in zip(fixture.CASES, (36, 6, 6), strict=True):
            self.assertEqual(len(set(review.all_inputs(suite))), n)
        for g in "BCD":
            for suite in fixture.CASES:
                files = fixture.projected(self.pins, suite, g)
                source = files[suite + "_probe.py"]
                if suite == "upload_switch":
                    self.assertNotIn(b"ReceiptGate", source)
                    self.assertIn(b"check_files(self.file_root)", source)
                    self.assertIn(b"!permit(req)", files[fixture.REGISTRY])
                    self.assertIn(b"maxRetries: 0, maxRedirects: 0", files[fixture.PORT])
                if suite == "answer_uncertain" and g in "CD":
                    self.assertIn(b"rust=True, require_answers=True", source)
                    self.assertNotIn(b'mode == "python"', source)
        with self.assertRaises(ValueError):
            fixture.projected(self.pins, "answer_uncertain", "A")
        with self.assertRaises(ValueError):
            fixture.replace("aaa", "a", "x")

    def test_answers_bound_to_actual_engine_and_program(self):
        item = review.receipt(self.log(), 0, self.meta, None, "chromium")
        self.assertTrue(item["passed"])
        for field, changed in (
            ("backend", "python"),
            ("engine", "webkit"),
            ("browserVersion", "1.2"),
            ("manifestSha256", "d" * 64),
            ("compressedFiles", dict(br=0, gzip=2)),
            ("checks", self.raw["checks"][:-1]),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                review.receipt(self.log(self.raw | {field: changed}), 0, self.meta, None, "chromium")
        with self.assertRaises(ValueError):
            review.receipt(
                self.log(facts=review.answer_uncertain.NATIVE[:-1]), 0, self.meta, None, "chromium"
            )
        with self.assertRaises(ValueError):
            review.receipt(self.log() + "\n" + self.log(), 0, self.meta, None, "chromium")

    def test_failed_steps_do_not_create_successful_operations(self):
        raw = self.raw | dict(
            checks=self.raw["checks"][:3], failed="internaldetail", kind="timeout", line=117
        )
        result = review.receipt(
            self.log(raw, review.answer_uncertain.NATIVE[:1]), 1, self.meta, None, "chromium"
        )
        self.assertFalse(result["passed"])
        self.assertEqual(result["failure"], "unverified")
        self.assertEqual(result["next"], review.answer_uncertain.CHECKS[3])
        self.assertEqual(len(result["native"]), 1)
        self.assertNotIn("internaldetail", json.dumps(result))
        row = review.receipt("no browser report", 1, self.meta, None, "chromium")
        self.assertFalse(row["passed"])
        self.assertFalse(row["assets"])
        self.assertEqual(row["native"], [])

    def test_delivery_must_match_each_target_and_phase(self):
        for case in review.delivery_switch.CASES:
            action, timing = case.split("-")
            calls = [] if action == "start" else ["turn/start"]
            if timing == "after":
                calls.append("turn/" + action)
            item = dict(first=calls, second=[], checks=4)
            self.assertEqual(review.native_counts("delivery_switch", case, [item], True), [item])
            for wrong in (dict(second=["turn/start"]), dict(first=[*calls, "turn/steer"]), dict(checks=4.0)):
                with self.assertRaises(ValueError):
                    review.native_counts("delivery_switch", case, [item | wrong], True)

    def test_upload_must_match_disk_and_raw_actions(self):
        clean = dict(
            resumes=1,
            originalBytes=20,
            secondFiles=0,
            threadStarts=0,
            starts=0,
            steers=0,
            interrupts=0,
            answers=0,
        )
        self.assertEqual(review.native_counts("upload_switch", None, [clean], True), [clean])
        for key in clean:
            wrong = clean | {key: (-1 if key == "resumes" else 1)}
            with self.assertRaises(ValueError):
                review.native_counts("upload_switch", None, [wrong], True)
        with self.assertRaises(ValueError):
            review.native_counts("upload_switch", None, [clean | dict(resumes=True)], True)

    def test_reopen_recalculates_logs_and_exit_codes(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve()
            expected = [(None, "chromium", "desktop")]
            data = self.log()
            log = path / "chromium-desktop.log"
            log.write_text(data)
            rc = log.with_suffix(".exit")
            rc.write_text("0")
            row = dict(
                engine="chromium",
                view="desktop",
                case=None,
                log=sha256(data.encode()).hexdigest(),
                **review.receipt(data, 0, self.meta, None, "chromium"),
            )
            (path / "results.json").write_text(json.dumps(dict(**self.meta, profiles=[row])))
            self.assertEqual(review.read_folder(path, self.meta, expected), [row])
            with self.assertRaises(ValueError):
                review.read_folder(path, self.meta, review.all_inputs("answer_uncertain"))
            rc.write_text("1")
            with self.assertRaises(ValueError):
                review.read_folder(path, self.meta, expected)
            rc.write_text("0")
            log.write_text(data + "\n")
            with self.assertRaises(ValueError):
                review.read_folder(path, self.meta, expected)
