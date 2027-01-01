"""Receipt and observation controls only. No service, browser, credentials or real updates."""

import json
import unittest

from poll_025 import MODES, NOTICES, verify
from poll_025_watch import BE, check_reference, projection


class PollReceipts(unittest.TestCase):
    def lines(self, case_to_change="", **changes):
        yield "Rust dist.sha256=web binary.sha256=bin"
        for case in MODES["offline"]:
            revoked = case == "revoked"
            row = dict(
                gets=1,
                posts=0,
                jobs=0,
                periods=[],
                states=NOTICES.get(case),
                closes=[1008 if revoked else 1012],
                observer={"notices": int(case != "restart"), "code": 1012},
                eventStreams=[1, int(not revoked)],
                identity=[
                    dict(
                        stage="offline H027 on foreground check",
                        status="failed",
                        failure="net::ERR_CONNECTION_REFUSED",
                    ),
                    dict(stage="explicit H027 after private restart", status=200),
                ],
            )
            if case == case_to_change:
                row.update(changes)
            yield f"PASS Rust {case}/offline-recheck F24-021 " + json.dumps(row)

    def test_incomplete_or_mislabelled_results(self):
        lines = list(self.lines())
        raw = "\n".join(lines)
        self.assertTrue(verify(raw, 0, "offline", "web", "bin"))
        self.assertFalse(verify(raw, 1, "offline", "web", "bin"))
        for index in range(1, len(lines)):
            reduced = "\n".join(lines[:index] + lines[index + 1 :])
            self.assertFalse(verify(reduced, 0, "offline", "web", "bin"))
        with self.assertRaises(ValueError):
            verify(raw, 0, "offline", "web", None)
        with self.assertRaises(ValueError):
            verify(raw, 0, "default", "web", "bin")

    def test_reject_substitutions(self):
        for case, changes in [
            ("restart", {"posts": 1}),
            ("planned", {"jobs": 1}),
            ("revoked", {"closes": [1012]}),
            ("expired", {"states": ["update", "restored", None]}),
            ("revoked", {"identity": [dict(stage="login", status=200)]}),
        ]:
            with self.assertRaises(ValueError):
                verify("\n".join(self.lines(case, **changes)), 0, "offline", "web", "bin")

    def test_diagnostic_is_opt_in(self):
        script = """  await watchClose()
  stage = 'explicit H027 after private restart'
  await Promise.all([page.waitForResponse(identity), button(offlineShell, '重新连接').click()])
  const line = error.stack"""
        original_observer = projection(script)
        self.assertNotIn("page.clock", original_observer)
        self.assertEqual(
            projection(script, True).replace(".then(() => page.clock.runFor(16))", ""), original_observer
        )
        self.assertIn("page.waitForResponse(identity)", original_observer)
        with self.assertRaises(ValueError):
            projection(script.replace("watchClose", "other"))

    def test_python_b_never_uses_a_candidate(self):
        pins = {"main": "shared", BE: "025"}
        row = dict(group="python-B", mode="offline", python="shared", fixture="025", binary=None, web="new")
        check_reference(row, pins, "new")
        for override in (
            dict(group="D"),
            dict(binary="exe"),
            dict(web="old"),
            dict(fixture="024"),
            dict(python="other"),
        ):
            with self.assertRaises(ValueError):
                check_reference(row | override, pins, "new")

    def test_python_source_receipt_is_separate_from_rust(self):
        raw = (
            "\n".join(self.lines())
            .replace("Rust dist.sha256=web binary.sha256=bin", "Python dist.sha256=web")
            .replace("PASS Rust", "PASS Python")
        )
        self.assertTrue(verify(raw, 0, "offline", "web", None))
        with self.assertRaises(ValueError):
            verify(raw, 0, "offline", "web", "bin")
