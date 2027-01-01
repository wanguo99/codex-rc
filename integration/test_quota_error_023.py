"""INT-102 offline negative controls. No real error message or identifier is retained."""

import json
from pathlib import Path
import re
from types import SimpleNamespace
import unittest
from uuid import uuid4

from batch import BE, ROOT, git, read_pins
import quota_error_023 as probe
import quota_error_023_results as results
from scripts.build.common import digest

MARKER = "fixture-generated-marker"


def reply(status, data):
    return SimpleNamespace(
        status_code=status,
        headers={"content-type": "application/json"},
        content=data if isinstance(data, bytes) else json.dumps(data).encode(),
    )


def description(source, path, pattern):
    return re.search(pattern, git(ROOT, "show", source + ":" + path).decode()).group(1)


class StrictQuota(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pins = read_pins(results.original.driver.PINS)
        cls.main, cls.backend = pins["main"], pins[BE]
        cls.auth = description(
            cls.main, "backend/codex_rc/http_contract.py", r'def __init__\(self, detail="([^"]+)"'
        )

    def setUp(self):
        self.auth_data = dict(code="AUTH_REQUIRED", requestId=str(uuid4()), detail=self.auth)

    def test_frozen_public_descriptions(self):
        inputs = (
            (401, "AUTH_REQUIRED", self.auth),
            (
                401,
                "AUTH_REQUIRED",
                description(
                    self.backend, "rust/src/auth.rs", r'const NO_LOGIN:.+ "AUTH_REQUIRED", "([^"]+)"'
                ),
            ),
            (409, "STALE_SCOPE", description(self.backend, "rust/src/web.rs", r'"STALE_SCOPE",\s*"([^"]+)"')),
            (
                503,
                "TARGET_READ_UNAVAILABLE",
                description(self.main, "backend/codex_rc/server/catalog.py", r'if resource else "([^"]+)"'),
            ),
        )
        seen = set()
        for status, code, detail in inputs:
            probe.validate(
                reply(status, dict(code=code, requestId=str(uuid4()), detail=detail)), MARKER, seen
            )
        self.assertEqual(len(seen), 4)

    def rejected(self, response):
        seen = set()
        with self.assertRaises(ValueError) as rejection:
            probe.validate(response, MARKER, seen)
        self.assertNotIn(MARKER, str(rejection.exception))
        self.assertNotIn(self.auth_data["requestId"], str(rejection.exception))
        self.assertNotIn(self.auth, str(rejection.exception))
        self.assertFalse(seen)

    def test_reject_nested_or_text_disclosures(self):
        for patch in (
            dict(rateLimits={"primary": {"usedPercent": 6.25}}),
            dict(windows=[{"remaining": "93.75%"}]),
            dict(extra={"nested": {"quota": "93.75%"}}),
            dict(detail={"windows": [{"usedPercent": 6.25}]}),
            dict(detail=[self.auth]),
            dict(detail=self.auth + " 93.75%"),
            dict(detail=self.auth + '{"windows":[{"usedPercent":6.25}]}'),
            dict(detail=self.auth + MARKER),
            dict(code=MARKER),
            dict(requestId=MARKER),
            dict(code="STALE_SCOPE"),
            dict(requestId=None),
        ):
            self.rejected(reply(401, self.auth_data | patch))

    def test_reject_ambiguous_wire_and_duplicate_identifier(self):
        good = reply(401, self.auth_data)
        probe.validate(good, MARKER, seen := set())
        with self.assertRaises(ValueError):
            probe.validate(good, MARKER, seen)
        for data in (
            b'{"detail":"93.75%",' + good.content[1:],
            b'{"\\u0064etail":"93.75%",' + good.content[1:],
            good.content[:-1] + b',"\\u0077indows":[]}',
            b'{"bad":',
            b"null",
            b"[]",
        ):
            self.rejected(reply(401, data))
        self.rejected(reply(409, self.auth_data))
        for names in (
            {},
            {"content-type": "text/plain"},
            {"content-type": "application/json", "x-rc-stub": "true"},
        ):
            good.headers = names
            self.rejected(good)

    def test_frozen_attempt_and_independent_business_verdict(self):
        archive = results.read(results.DOC)
        previous = results.prior()
        live = archive["live"]
        self.assertEqual(archive["groups"], results.assess(previous, live))
        self.assertEqual(live["probe"], digest(Path(probe.__file__)))
        self.assertEqual(archive["assessor"], digest(Path(results.__file__)))
        self.assertEqual(archive["previousReceipt"], digest(results.REFERENCE))
        self.assertEqual(archive["cold"], digest(Path(results.original.control.__file__)))
        self.assertEqual((archive["strictExit"], archive["loginLossExit"]), (0, 1))
        self.assertEqual([archive["groups"][key]["inFlight"] for key in "BD"], [503, 409])
        for rows in live["observations"].values():
            self.assertEqual(len(rows), 4)
            with self.assertRaises(ValueError):
                results.verify(rows[:3])
            for change in (
                dict(checked=True),
                dict(marked=False),
                dict(distinct=False),
                dict(extra="private"),
            ):
                with self.assertRaises(ValueError):
                    results.verify(rows[:3] + [rows[3] | change])
        with self.assertRaises(ValueError):
            results.assess(previous, dict(live, attempt=previous["primary"]["attempt"]))
