"""Offline guards for the 007 WebKit H101 transport comparison."""

from copy import deepcopy
import json
import unittest

from batch import ROOT
from scripts.build.common import read
from transition_sources import validate
import upload_switch as original
import upload_transport as lab
import upload_transport_results as audit


class Instrumentation(unittest.TestCase):
    def test_select_only_observed_webkit_and_a_control(self):
        for relay in (False, True):
            selected = [(g, engine, view) for g in "ABCD" for _, engine, view in lab.selection(g, relay)]
            self.assertEqual(len(selected), 8 if relay else 9)
            self.assertEqual(sum(engine == "webkit" for _, engine, _ in selected), 8)
            if not relay:
                self.assertIn(("A", "chromium", "desktop"), selected)

    def test_projections_keep_real_xhr_allowlist_timing_and_disk_guards(self):
        pins = read(ROOT / "integration/batches/007.json")
        for group in "AD":
            source = audit.review.projected(pins, lab.SUITE, group)
            saved = deepcopy(source)
            for relay in (False, True):
                files = lab.project(source, relay)
                self.assertEqual(source, saved)
                self.assertEqual(lab.BRIDGE in files, relay)
                self.assertIn(b"return Reflect.apply(send, this, arguments)", files[lab.JS])
                self.assertIn(b"await events('abort', 'loadend')", files[lab.JS])
                self.assertIn(b"!permit(req)", files[lab.REGISTRY])
                self.assertIn(b"return dispatch(route)", files[lab.REGISTRY])
                self.assertIn(b"saved.read_bytes() == CONTENT", files[lab.PY])
                route = files[lab.PORT]
                self.assertEqual(route.count(b"route.fetch("), 1)
                self.assertIn(b"await route.fulfill({ response })", route)
                self.assertIn(b"assert.equal(response.status(), 201)", route)
                self.assertIn(b"assert.deepEqual(await response.json()", route)
                self.assertIn(b"maxRetries: 0, maxRedirects: 0, timeout: 4000", route)
                self.assertIn(b"delay(4000, false", route)
                if relay:
                    self.assertIn(b"postData: await relayFile(req)", route)
                    self.assertIn(b"window.sentFile = file", files[lab.JS])
                    self.assertIn(b"await file.arrayBuffer()", files[lab.BRIDGE])
                    self.assertNotIn(b"synthetic-first", files[lab.BRIDGE])
                else:
                    self.assertIn(b"route.fetch({ maxRetries:", route)
                    self.assertNotIn(b"postData:", route)

    def test_no_injection_at_missing_or_ambiguous_sites(self):
        pins = read(ROOT / "integration/batches/007.json")
        files = audit.review.projected(pins, lab.SUITE, "A")
        for altered in (b"", files[lab.PORT] * 2):
            with self.assertRaisesRegex(ValueError, "Fixture site changed"):
                lab.project(files | {lab.PORT: altered}, False)


class Records(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = read(ROOT / "docs/acceptance/007/upload-transport.json")

    def test_full_coverage_and_separate_failures(self):
        validate("007", self.record)
        self.assertEqual(sum(r["passed"] for r in self.record["observed"].values()), 1)
        self.assertEqual(len(self.record["relay"]), 8)
        for key, row in self.record["relay"].items():
            self.assertEqual(row["checks"][:6], original.CHECKS[:6])
            self.assertEqual(self.record["observed"][key]["transport"]["status"], 422)
            self.assertEqual(row["transport"]["status"], 201)
            if not row["passed"]:
                self.assertEqual(row["next"], "FE3.account.scope")
                self.assertEqual(row["boundary"], dict(errors={"resize": 1}, blocked=0))
                self.assertEqual(row["native"], [])

    def test_wrong_host_control_duplicate_or_present_buffer_rejected(self):
        data = self.record["observed"]
        for key in ("A-chromium-desktop", "D-webkit-touch"):
            with self.assertRaisesRegex(ValueError, "Missing control"):
                audit.check_missing({k: v for k, v in data.items() if k != key})
        for delta in (
            dict(bufferBytes=0, hasBuffer=True),
            dict(status=201),
            dict(permitted=0),
            dict(dispatched=True),
            dict(files=2),
            dict(status=403),
            dict(relayedBytes=20),
        ):
            rows = deepcopy(data)
            rows["A-webkit-desktop"]["transport"] |= delta
            with self.assertRaises(ValueError):
                audit.check_missing(rows)

    def test_writes_events_and_response_cannot_be_inferred_from_201(self):
        for field, delta in (
            ("transport", {"aborts": 0}),
            ("transport", {"ends": 2}),
            ("transport", {"errors": 1}),
            ("transport", {"relayedBytes": 0}),
            ("transport", {"responseVerified": 1}),
            ("storage", {"exact": False}),
            ("storage", {"secondFiles": 1}),
            ("storage", {"originalBytes": 0}),
            ("storage", {"stages": 1}),
            ("storage", {"private": "value"}),
        ):
            row = deepcopy(self.record["relay"]["A-webkit-desktop"])
            row[field] |= delta
            with self.assertRaises(ValueError):
                audit.validate_row(row, True)
        row = deepcopy(self.record["relay"]["A-webkit-touch"])
        row["exit"] = 0
        row["passed"] = True
        with self.assertRaises(ValueError):
            audit.validate_row(row, True)

    def test_duplicate_missing_and_cross_view_device_evidence(self):
        row = self.record["observed"]["A-webkit-desktop"]
        raw = (
            json.dumps(
                dict(
                    checks=[
                        dict(
                            id=original.CHECKS[0],
                            check="scripts/frontend_acceptance/upload_switch_pair.mjs:121",
                            viewport=dict(width=1360, height=840),
                            input="mouse",
                        )
                    ],
                    transport=row["transport"],
                )
            )
            + "\nSTORAGE "
            + json.dumps(row["storage"])
        )
        self.assertEqual(audit.evidence(raw, row), row)
        for bad in ("", raw + "\n" + raw, raw.replace("mouse", "touch"), raw.replace(":121", ":122")):
            with self.assertRaises(ValueError):
                audit.evidence(bad, row)
