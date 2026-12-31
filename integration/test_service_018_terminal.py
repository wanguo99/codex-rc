"""Both services must reach the browser case and the unchanged host verification."""

import shutil
import subprocess
import unittest

from batch import BE, ROOT, git
import service_018_close as close
import service_018_terminal as probe


class TerminalTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_driver_inputs_are_not_product_code(self):
        pins, _ = probe.service.reviewed([probe.SUITE])
        raw = git(ROOT, "show", pins[BE] + ":scripts/rust_terminal_browser.mjs")
        for engine in probe.CASES:
            for observe in (True, False):
                data = probe.browser(raw, engine, observe)
                subprocess.run(["node", "--input-type=module", "--check"], input=data, check=True)
                self.assertIn((engine + ".launch").encode(), data)
                self.assertIn(b"assert.deepEqual(sent, [])", data)
                self.assertEqual(b"INT paste" in data, observe and engine == "firefox")
                self.assertEqual(b"INT replacement" in data, observe and engine == "webkit")
        with self.assertRaises(ValueError):
            probe.browser(raw + b" ", "firefox", True)
        observed = close.browser(raw, "webkit", True)
        subprocess.run(["node", "--input-type=module", "--check"], input=observed, check=True)
        for key in [b"pageerror", b"console", b"socketerror", b"PROBE replacement"]:
            self.assertIn(key, observed)

    def test_page_errors_require_their_own_service_marker(self):
        steps = {"Python": dict(completed=True), "Rust": dict(completed=False)}
        raw = "Python replacement\nPROBE replacement 2 1 3\nPASS Python replacement\n"
        self.assertEqual(close.readback(raw, steps), {"Python": dict(page=2, console=1, terminal=3)})
        for invalid in [
            raw + raw,
            "PROBE replacement 1 0 0",
            "Python replacement",
            raw + "PROBE replacement 1 0 1",
        ]:
            with self.assertRaises(ValueError):
                close.readback(invalid, steps)

    def test_socket_error_does_not_become_a_clean_close(self):
        log = "Python replacement\nINT replacement 1 0 1\nPASS Python replacement\nRust replacement\nINT replacement 0 1 1\nPASS Rust replacement"
        result = probe.outcomes(log, "webkit", True)
        self.assertEqual(result["Rust"]["sockets"], [0, 1, 1])
        with self.assertRaises(ValueError):
            probe.outcomes(log.replace("INT replacement 0 1 1", ""), "webkit", True)
        self.assertFalse(probe.outcomes("Python paste\n", "firefox", False)["Rust"]["started"])

    def test_synthetic_paste_requires_all_five_events(self):
        log = "Python paste\n" + 5 * "INT paste 0\n" + "PASS Python paste"
        data = probe.outcomes(log, "firefox", True)
        self.assertEqual(data["Python"]["originalPaste"], [0] * 5)
        with self.assertRaises(ValueError):
            probe.outcomes(log.replace("INT paste 0\n", "", 1), "firefox", True)
        with self.assertRaises(ValueError):
            probe.outcomes("Rust paste\nPASS Rust paste", "firefox", False)
        result = probe.outcomes("Rust paste\nPASS Rust paste", "firefox", False, candidate_only=True)
        self.assertFalse(result["Python"]["started"])
        self.assertTrue(result["Rust"]["completed"])


if __name__ == "__main__":
    unittest.main()
