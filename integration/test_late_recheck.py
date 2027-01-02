"""INT-038. Keep the original service response and fail closed when either observer is missing."""

import json
import shutil
import subprocess
import unittest

from batch import BE, ROOT, git, read_pins
import late_recheck as probe


class LateTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_locked_drivers(self):
        pin = read_pins(probe.PINS)[BE]
        raw = git(ROOT, "show", pin + ":" + probe.JS)
        wrapper = git(ROOT, "show", pin + ":" + probe.PY)
        for early, cancel in ((False, False), (True, False), (False, True)):
            data = probe.browser(raw, early, cancel)
            subprocess.run(["node", "--input-type=module", "--check"], input=data, check=True)
            self.assertLess(data.index(b"page.on('requestfailed'"), data.index(b"await Promise.all([pending"))
            self.assertEqual(data.count(b"route.fetch("), 1)
            self.assertIn(b"route.fulfill({ response })", data)
            self.assertIn(b"r.request() === request", data)
            self.assertIn(b"page.setDefaultTimeout(12000)", data)
        compiled = probe.driver(wrapper)
        compile(compiled, probe.PY, "exec")
        self.assertIn(b"finally:\n                    tickets = success", compiled)
        with self.assertRaises(ValueError):
            probe.browser(raw + b" ", False, False)
        with self.assertRaises(ValueError):
            probe.driver(wrapper + b" ")

    def test_preserve_partial_data_and_reject_untrusted_values(self):
        failed = 'INT late {"switch":1,"post":6,"failed":27,"aborted":1,"timeout":12070}'
        self.assertEqual(probe.facts(failed)[0]["aborted"], 1)
        with self.assertRaises(ValueError):
            probe.validate(probe.facts(failed))
        for bad in (dict(switch=True), dict(aborted=-1), dict(url=1), dict(status="201"), dict(frame=999999)):
            with self.assertRaises(ValueError):
                probe.facts("INT late " + json.dumps(bad))

    def test_positive_needs_both_services_and_both_page_snapshots(self):
        events = []
        for rust in (0, 1):
            for action in (0, 1):
                row = dict(
                    kind="late",
                    switch=action,
                    post=0,
                    captured=1,
                    service=2,
                    delivery=5,
                    fulfilled=6,
                    response=6,
                    status=201,
                    finished=7,
                    visible=0,
                    rendered=0,
                    completed=8,
                )
                suffix = "BeforeReenter" if action else ""
                row.update(
                    {
                        k + suffix: v
                        for k, v in dict(
                            started=1, received=201, parsed=1, watched=1, visible=0, rendered=0
                        ).items()
                    }
                )
                if action:
                    row.update(held=3, unlock=6, identity=7, alternate=1)
                events.append(row)
            events.append(dict(kind="post", rust=rust, count=5, switched=1, exposed=0, peer=0))
        probe.validate(events)
        for index, change in (
            (0, dict(status=401)),
            (3, dict(duplicate=3)),
            (4, dict(timeout=12000)),
            (4, dict(identity=2)),
            (4, dict(renderedBeforeReenter=1)),
            (4, dict(parsedBeforeReenter=0)),
            (5, dict(switched=2)),
            (2, dict(peer=1)),
            (5, dict(count=6)),
        ):
            with self.assertRaises(ValueError):
                probe.validate([row | change if i == index else row for i, row in enumerate(events)])


if __name__ == "__main__":
    unittest.main()
