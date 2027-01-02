"""015 upload receipts, fixtures and controls. Never run services or browsers here."""

from copy import deepcopy
import unittest

from scripts.build.common import read
import upload_focus as run
import upload_focus_delay as delay
import upload_focus_delay_results as delayed
import upload_focus_dialog as pilot
import upload_focus_inline as inline
import upload_focus_paste as paste
import upload_focus_reads as reads
import upload_focus_results as proof


class UploadFocus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.books = {k: read(run.PUBLIC / (k + ".json")) for k in proof.BOOKS}
        cls.fake = cls.books["upload-controls"]["lanes"]
        cls.live = cls.books["upload-destination"]["lanes"]

    def test_fixed_sources_and_groups(self):
        for book, data in self.books.items():
            proof.validate(book, data)
            bad = deepcopy(data)
            bad["source"]["groups"]["D"]["service"] = "0" * 64
            with self.assertRaises(ValueError):
                proof.validate(book, bad)
            with self.assertRaises(ValueError):
                proof.validate(book, data | {"runtime": not data["runtime"]})
        with self.assertRaises(ValueError):
            proof.validate("upload-controls", self.books["upload-destination"])

    def test_unchanged_cases_are_same_commands(self):
        original = run.lab.profiles("directory")
        self.assertEqual(len(original), 12)
        self.assertEqual(len(run.profiles("directory")), 16)
        for key in original:
            self.assertEqual(run.arguments("directory", key), run.lab.arguments("directory", key))
        for lane, module in proof.DRIVERS.items():
            profiles = module.profiles(lane)
            for label in profiles:
                self.assertIn(label[0], "BD" if lane in proof.BOOKS["upload-destination"] else "B")
                engine, command = module.arguments(lane, label)
                self.assertEqual(engine, label.split("-")[1])
                if lane in proof.BOOKS["upload-destination"]:
                    self.assertIn("-B", command)
                    self.assertNotIn("--narrow", command)
                else:
                    self.assertIn("--test-concurrency=1", command)
            with self.assertRaises(ValueError):
                module.arguments(lane, "A-chromium-desktop-late")
        self.assertEqual(sum(len(proof.titles("mock", k)) for k in proof.profiles("mock")), 78)

    def test_pilot_kept_separate(self):
        initial = self.fake["dialog"]["first"]
        self.assertEqual(initial["counts"], {"invalid-selection": 6})
        row = initial["results"]["B-chromium-desktop"]
        self.assertEqual(row["failed"], list(range(1, 11)))
        self.assertTrue(all(v["line"] == 99 for v in row["faults"]))
        for script, old in pilot.projected().items():
            current = inline.projected()[script]
            self.assertIn(b"name: 'kept.txt'", old)
            self.assertIn(b"name: 'a.b'", current)
            for pattern in (
                b"textFileBytes: 5",
                b"projectFileBytes: 24",
                b"setDefaultTimeout(8000)",
                b"assert.",
            ):
                self.assertEqual(old.count(pattern), current.count(pattern))
        paste_js = next(iter(paste.projected().values()))
        self.assertIn(b"new DataTransfer()", paste_js)
        self.assertNotIn(b"navigator.clipboard", paste_js)
        with self.assertRaises(ValueError):
            proof.validate_browser("dialog", row["label"], row | {"result": "passed"})

    def test_focus_and_cancellation(self):
        key = "B-chromium-desktop"
        row = self.fake["inline"]["first"]["results"][key]
        data = row["observations"][0]
        self.assertEqual(data["kind"], "cancel")
        self.assertFalse(data["restored"])
        self.assertTrue(data["bodyAtMount"] and data["bodyAfter"])
        for changed in (
            {"posts": 1},
            {"clicks": [0, 1]},
            {"initialCancel": False},
            {"cancelFocused": False},
            {"cycles": 2},
            {"wire": True},
            {"attachment": False},
            {"draft": False},
            {"writes": 1},
            {"restored": True},
            {"complete": True},
            {"debug": "text"},
        ):
            with self.assertRaises(ValueError):
                proof.observation("inline", key, "cancel", data | changed, True)
        old = self.fake["paste"]["first"]["results"][key]["observations"][0]
        self.assertTrue(old["triggerAtMount"] and old["restored"])
        with self.assertRaises(ValueError):
            proof.observation("paste", key, "cancel", old | {"restored": False}, False)

    def test_wrong_receipt_and_real_file_are_different(self):
        key = "B-webkit-desktop"
        for item in self.fake["inline"]["first"]["results"][key]["observations"][5:]:
            self.assertEqual(item["stopped"], item["kind"] != "stable")
            self.assertEqual(item["wire"], 1)
            for update in (
                {"wire": 0},
                {"correctBody": False},
                {"clicks": [1, 0]},
                {"errors": 1},
                {"status": 422},
            ):
                with self.assertRaises(ValueError):
                    proof.observation("inline", key, item["kind"], item | update, False)

    def test_delay_and_transport_not_interchangeable(self):
        script = delay.projected()[delay.PAIR]
        self.assertIn(b"return route.fallback()", script)
        self.assertNotIn(b"route.fetch(", script)
        self.assertNotIn(b"route.fulfill(", script)
        for label, row in self.live["delay"]["first"]["results"].items():
            g, _, _, case = label.split("-")
            page, host = row["page"], row["host"]
            same = case.endswith("Same")
            self.assertEqual(page["statuses"], [201])
            self.assertEqual(row["exit"], 0)
            self.assertEqual(row["result"], "confirmed-original" if same else "changed-directory")
            self.assertEqual(host["changedExact"], int(not same))
            self.assertEqual(host["originalExact"], int(same))
            self.assertEqual(delayed.verdict(g, case, page, host | {"original": 2}), "storage-mismatch")
            for patch in (
                {"forwarded": 1 - page["forwarded"]},
                {"confirmFocused": False},
                {"catalogBefore": 1},
                {"attempts": 2},
                {"exactReceipts": 0},
            ):
                with self.assertRaises(ValueError):
                    delayed.verdict(g, case, page | patch, host)
            for change in ({"sentSizes": [0]}, {"movedCatalog": 1}, {"sameScope": False}, {"held": 2}):
                with self.assertRaises(ValueError):
                    delayed.verdict(g, case, page | {"transport": page["transport"] | change}, host)

    def test_original_failure_replay_kept(self):
        for lane in ("directory", "delay", "reads", "inline"):
            trials = (self.live if lane in self.live else self.fake)[lane]
            with self.assertRaises(ValueError):
                proof.validate_attempts(lane, {"first": trials["first"]})
            with self.assertRaises(ValueError):
                proof.validate_attempts(lane, {"first": trials["first"], "retry": trials["first"]})
            altered = deepcopy(trials)
            row = next(iter(altered["retry"]["results"].values()))
            row["log"] = "0" * 64
            with self.assertRaises(ValueError):
                proof.validate_attempts(lane, altered)
        first = self.live["directory"]["first"]["results"]["B-chromium-desktop-late"]
        self.assertEqual(first["reason"], "timeout")
        self.assertEqual(first["partial"]["attempts"], 0)
        self.assertFalse(first["host"]["verified"])
        with self.assertRaises(ValueError):
            proof.validate_row("directory", first["label"], first | {"result": "reselect"}, None)

    def test_same_tick_correlation_is_not_a_caller_id(self):
        for key in reads.profiles(reads.LANE):
            row = deepcopy(self.live["reads"]["first"]["results"][key])
            if key.endswith(("-single", "-standalone")):
                (held,) = [r for r in row["reads"]["reads"] if r["held"]]
                held["paired"] = True
                with self.assertRaises(ValueError):
                    proof.validate_row("reads", key, row, None)
            else:
                row["reads"]["choices"] = 0
                with self.assertRaises(ValueError):
                    proof.validate_row("reads", key, row, None)


if __name__ == "__main__":
    unittest.main()
