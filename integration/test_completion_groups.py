"""Offline invariants for 007 B/C/D terminal completion, including negative evidence."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from batch import ROOT
import completion
import completion_groups as lab
import completion_groups_results as result
from scripts.build.common import digest, read


class Receipt(unittest.TestCase):
    def setUp(self):
        self.served = dict(
            publicFiles=2,
            compressedFiles={"br": 1, "gzip": 1},
            manifestSha256="a" * 64,
            compressedSha256="b" * 64,
        )
        self.terminal = dict(emitted=2, replays=1, webAnswers=0)

    def fake(self, label):
        group, engine, view = label.split("-")
        return dict(
            backend="python" if group == "B" else "rust",
            engine=engine,
            browserVersion=result.VERSIONS[engine],
            checks=result.field_checks(group, view),
            **self.served,
        )

    def raw(self, label):
        field = "DELIVERY " if label.startswith("B-") else "TERMINAL "
        counts = completion.EXPECTED if label.startswith("B-") else self.terminal
        return json.dumps(self.fake(label)) + "\n" + field + json.dumps(counts)

    def test_all_combinations_and_scope(self):
        for label in lab.PROFILES:
            with self.subTest(label=label):
                row = result.summarize(label, 0, self.raw(label), self.served)
                self.assertTrue(row["passed"])
                if label.startswith("B-"):
                    self.assertEqual(row["delivery"], completion.EXPECTED)
                    self.assertNotIn("terminal", row)
                else:
                    self.assertEqual(row["terminal"], self.terminal)
                    self.assertNotIn("delivery", row)

    def test_no_cross_service_or_view_substitution(self):
        label = "C-chromium-desktop"
        for bad in ("B-chromium-desktop", "C-firefox-desktop", "C-chromium-touch"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                result.summarize(label, 0, self.raw(bad), self.served)
        for edit in (
            dict(backend="python"),
            dict(browserVersion="0.1"),
            dict(compressedSha256="c" * 64),
            dict(manifestSha256="d" * 64),
            dict(boundary={"errors": 1}),
            dict(failed="generic"),
            dict(serviceChecks=[{"id": "unexpected"}]),
        ):
            with self.subTest(key=next(iter(edit))), self.assertRaises(ValueError):
                raw = json.dumps(self.fake(label) | edit) + "\nTERMINAL " + json.dumps(self.terminal)
                result.summarize(label, 0, raw, self.served)

    def test_missing_wrong_or_duplicate_terminal_counts(self):
        label = "D-webkit-touch"
        first, last = self.raw(label).splitlines()
        invalid = [first, last, self.raw(label) + "\n" + first, self.raw(label) + "\n" + last]
        for delta in (
            dict(webAnswers=1),
            dict(webAnswers=False),
            dict(emitted=1),
            dict(replays=0),
            dict(replays=True),
            dict(posts=1),
        ):
            invalid.append(first + "\nTERMINAL " + json.dumps(self.terminal | delta))
        for raw in invalid:
            with self.assertRaises(ValueError):
                result.summarize(label, 0, raw, self.served)
        for edit in (dict(posts=2), dict(queued=True), dict(webAnswers=1)):
            with self.assertRaises(ValueError):
                b = "B-firefox-desktop"
                raw = json.dumps(self.fake(b)) + "\nDELIVERY " + json.dumps(completion.EXPECTED | edit)
                result.summarize(b, 0, raw, self.served)

    def test_guard_both_clients_and_scripts(self):
        label = "D-webkit-touch"
        for delta in (dict(id="FE3.account.scope"), dict(check="other.mjs:12"), dict(input="mouse")):
            with self.subTest(key=next(iter(delta))), self.assertRaises(ValueError):
                frame = self.fake(label)
                frame["checks"][0] |= delta
                result.summarize(
                    label, 0, json.dumps(frame) + "\nTERMINAL " + json.dumps(self.terminal), self.served
                )
        with self.assertRaises(ValueError):
            frame = self.fake(label)
            frame["checks"].pop()
            result.summarize(
                label, 0, json.dumps(frame) + "\nTERMINAL " + json.dumps(self.terminal), self.served
            )

    def test_no_private_text_or_false_terminal_on_nonzero_exit(self):
        label = "D-firefox-desktop"
        frame = self.fake(label) | dict(failed="private", kind="private", line=999)
        frame["checks"][0]["scope"] = "private"
        for raw in (json.dumps(frame), "private", self.raw(label)):
            row = result.summarize(label, 1, raw, self.served)
            self.assertFalse(row["passed"])
            self.assertNotIn("private", json.dumps(row))
            self.assertNotIn("line", row)
            self.assertNotIn("terminal", row)

    def test_log_order_completeness_and_repeat_only_on_failure(self):
        common = dict(groups={k: dict(served=self.served) for k in "BCD"})

        def publish(folder, labels, failed=None):
            folder.mkdir()
            (folder / "source.json").write_text(json.dumps(common))
            with (folder / "outcomes.jsonl").open("x") as file:
                for label in labels:
                    path = folder / (label + ".log")
                    path.write_text("test error" if label == failed else self.raw(label))
                    print(
                        json.dumps(dict(label=label, exit=int(label == failed), log=digest(path))), file=file
                    )

        with TemporaryDirectory() as tmp:
            first = Path(tmp).resolve() / "first"
            retry = first.with_name("retry")
            failed = lab.PROFILES[-1]
            publish(first, lab.PROFILES, failed)
            publish(retry, [failed])
            rows = result.combine(common, first, [retry])["attempts"]
            self.assertFalse(rows["suite"][failed]["passed"])
            self.assertTrue(rows["retry1"][failed]["passed"])
            for paths in ((retry, []), (first, [first]), (first, [retry, retry])):
                with self.assertRaises(ValueError):
                    result.combine(common, *paths)
            (retry / (failed + ".log")).write_text("changed")
            with self.assertRaisesRegex(ValueError, "Changed log"):
                result.combine(common, first, [retry])


class Publication(unittest.TestCase):
    def test_007_sources_profiles_and_observation_fields(self):
        data = read(ROOT / "docs/acceptance/007/completion-groups.json")
        result.validate(data)
        self.assertEqual(len(data["attempts"]["suite"]), 18)
        for key, mutation in (
            ("B", {"scope": "rust-binary"}),
            ("C", {"run": "other"}),
            ("D", {"binary": "f" * 64}),
        ):
            copy = deepcopy(data)
            copy["groups"][key] |= mutation
            with self.assertRaises(ValueError):
                result.validate(copy)
        copy = deepcopy(data)
        for group in "BD":
            copy["groups"][group]["served"]["compressedSha256"] = "9" * 64
        with self.assertRaisesRegex(ValueError, "Different Web"):
            result.validate(copy)
        for delta in (dict(delivery=completion.EXPECTED), dict(checks=[]), dict(extra="private")):
            copy = deepcopy(data)
            copy["attempts"]["suite"]["C-chromium-desktop"] |= delta
            with self.assertRaises(ValueError):
                result.validate(copy)
