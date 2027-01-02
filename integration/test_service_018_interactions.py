"""The unavailable observation must not turn a missing or delivered reply into a pass."""

import unittest

from batch import BE, ROOT, git
import service_018_interactions as probe


class InteractionTests(unittest.TestCase):
    def test_guard_retained(self):
        pins, _ = probe.service.reviewed(("pending_revisions",))
        raw = git(ROOT, "show", pins[BE] + ":" + probe.SCRIPT)
        code = probe.driver(raw)
        compile(code, "<observed>", "exec")
        self.assertIn(probe.GUARD, code)
        self.assertIn('check(old["key"] not in unavailable.text', code)
        with self.assertRaises(ValueError):
            probe.driver(raw + b" ")

    def test_observe_both_sides(self):
        log = "INT held 404 409 0\nINT held 503 409 0"
        result = probe.observe(log)
        self.assertEqual(result["Python"]["H091"], 404)
        self.assertEqual(result["Rust"]["H091"], 503)
        for bad in [log.splitlines()[0], log[:-1] + "1", log.replace("503", "200")]:
            with self.assertRaises(ValueError):
                probe.observe(bad)


if __name__ == "__main__":
    unittest.main()
