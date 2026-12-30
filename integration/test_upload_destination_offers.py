"""Ordinary clicks in isolated oversize offers. Validate attribution offline."""

import subprocess
import unittest
from datetime import datetime

from test_upload_destination_extra import example
import upload_destination_offers as offers
import upload_destination_offer_controls as controls
from scripts.build.common import read


class Offer(unittest.TestCase):
    def test_identical_action_with_separate_candidate_groups(self):
        reference = read(controls.REFERENCE)
        current = read(controls.REFERENCE.with_name("upload-destination-offer-controls.json"))
        self.assertEqual(current["source"], controls.binding())
        self.assertGreater(
            datetime.fromisoformat(current["startedUtc"]), datetime.fromisoformat(reference["completedUtc"])
        )
        for label, pair in controls.GROUPS.items():
            test = controls.projected(label)
            previous = offers.projected(pair)
            self.assertEqual(list(test.values())[1], list(previous.values())[1])
            for name in test:
                self.assertRegex(name, r"^[a-z0-9_]+_pair\.(?:py|mjs)$")
            row = current["attempts"][label]
            prior = reference["attempts"][pair]
            offers.validate(pair, prior)
            controls.validate(label, row)
            self.assertEqual(row["result"], "blocked-offer")
            self.assertEqual(prior["result"], "changed-directory")
            self.assertEqual(row["transfer"]["held"], prior["transfer"]["held"])
            with self.assertRaises(ValueError):
                controls.validate(label, prior)
            with self.assertRaises(ValueError):
                controls.validate(label, row | dict(transfer=row["transfer"] | dict(held=0)))

    def test_names_and_native_click_controls(self):
        self.assertEqual(offers.binding()["first"], offers.SOURCE)
        self.assertEqual(len(offers.PROFILES), 4)
        for key in offers.PROFILES:
            files = offers.projected(key)
            for name in files:
                self.assertRegex(name, r"^[a-z0-9_]+_pair\.(?:py|mjs)$")
            py, js = files.values()
            compile(py, "synthetic", "exec")
            self.assertNotIn(b"force:", js)
            self.assertNotIn(b"route.fulfill", js)
            self.assertIn(b"await activate(confirm)", js)
            self.assertIn(b"await confirm.isDisabled()", js)
            subprocess.run(["node", "--input-type=module", "--check", "-"], input=js, check=True, timeout=5)

    def test_click_and_destination_are_separate(self):
        report, host = example("A-chromium-desktop-waiting")
        page = report["checks"][0]["scope"]
        state = dict(
            clicks=0, cancels=1, held=0, released=0, realClick=False, becameDisabled=False, deferred=False
        )
        self.assertEqual(offers.classify("A-automatic", state, page, host), "blocked-offer")
        page["confirmDisabled"] = False
        self.assertEqual(
            offers.classify("A-automatic", state | dict(becameDisabled=True), page, host),
            "disabled-before-click",
        )
        page["transport"].update(movedControl=1, sequence=["new"])
        pressed = state | dict(clicks=1, realClick=True, cancels=0, deferred=True, held=1, released=1)
        self.assertEqual(offers.classify("A-deferred", pressed, page, host), "clicked-without-upload")
        page.update(statuses=[201], attempts=1, exactReceipts=1, successNotice=True)
        page["transport"].update(sentSizes=[1048577], sequence=["new", "post"])
        self.assertEqual(offers.classify("A-deferred", pressed, page, host), "storage-mismatch")
        host.update(changed=1, changedExact=1)
        self.assertEqual(offers.classify("A-deferred", pressed, page, host), "changed-directory")
        for edit in (
            dict(released=0),
            dict(held=0),
            dict(clicks=0),
            dict(realClick=False),
            dict(cancels=1),
            dict(unexpected="extra"),
        ):
            with self.assertRaises(ValueError):
                offers.classify("A-deferred", pressed | edit, page, host)
