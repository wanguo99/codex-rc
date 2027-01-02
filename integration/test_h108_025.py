"""Offline checks only. Never require a constructed candidate to test the receipt parser."""

from hashlib import sha256
import unittest

from batch import BE, ROOT, git, read_pins
import h108_025 as driver


def receipt(names, routes=4):
    body = [f"H108 {name} {index + 1}" for index, name in enumerate(names)]
    return "\n".join(
        [
            "Rust switch",
            *body,
            "PASS Rust switch",
            f"PASS: {routes} v2 HTTP operations validated against the reference route models",
        ]
    )


WATCH = (
    "native-0 native-1 abort-signal release native-resumed reader-closed replacement-new browser-done".split()
)
BARRIER = "native-0 native-1 busy-1 abort-signal reader-closed release native-resumed replacement-new browser-done end-0".split()


class HistoryChecks(unittest.TestCase):
    def test_fixed_source(self):
        self.assertEqual(driver.digest(driver.PINS), driver.LOCK)
        pin = read_pins(driver.PINS)[BE]
        for name, expected in driver.ORIGINAL.items():
            source = git(ROOT, "show", pin + ":scripts/" + name)
            self.assertEqual(sha256(source).hexdigest(), expected)
        source = git(ROOT, "show", pin + ":scripts/" + driver.SCRIPT).decode()
        for mode in driver.OBSERVERS:
            observed = driver.projection(source, mode)
            compile(observed, mode, "exec")
            for line in source.splitlines():
                if line.strip().startswith(("check(", "assert ", "expected = ")):
                    self.assertIn(line, observed)
            self.assertEqual(
                "await asyncio.wait_for(asyncio.shield(host.watching)" in observed, mode == "barrier"
            )
            self.assertEqual("await host.snapshot" in observed, mode == "barrier")

    def test_distinct_modes(self):
        self.assertEqual(driver.observation("switch", 0, receipt([]))["events"], {})
        self.assertIn("reader-closed", driver.observation("watch", 0, receipt(WATCH))["events"])
        early = WATCH.copy()
        early.remove("reader-closed")
        early.insert(2, "reader-closed")
        driver.observation("watch", 0, receipt(early))
        driver.observation("barrier", 0, receipt(BARRIER, 5))
        for mode, text in (
            ("switch", receipt(WATCH)),
            ("watch", receipt([])),
            ("watch", receipt(BARRIER, 5)),
            ("barrier", receipt(WATCH)),
            ("barrier", receipt(BARRIER)),
            ("switch", receipt([], 1)),
        ):
            with self.assertRaises(ValueError):
                driver.observation(mode, 0, text)

    def test_missing_or_revived_read(self):
        for old, new in (
            ("native-1", "native-2"),
            ("replacement-new", "replacement-same"),
            ("abort-signal", "abort"),
            ("release", "another"),
            ("native-resumed", "native-2"),
            ("browser-done", "browser-done 8\nH108 native-2"),
        ):
            with self.assertRaises(ValueError):
                driver.observation("watch", 0, receipt(WATCH).replace(old, new))
        with self.assertRaises(ValueError):
            driver.observation("watch", 1, receipt(WATCH))
        with self.assertRaises(ValueError):
            driver.observation("watch", 0, receipt(WATCH + ["reader-closed"]))

    def test_barrier_requires_actual_close_and_zero_reads(self):
        for old, new in (
            ("busy-1", "busy-0"),
            ("end-0", "end-1"),
            ("reader-closed 5\nH108 release 6", "release 5\nH108 reader-closed 6"),
            ("reader-closed 5", "reader-closed 3"),
        ):
            with self.assertRaises(ValueError):
                driver.observation("barrier", 0, receipt(BARRIER, 5).replace(old, new))


if __name__ == "__main__":
    unittest.main()
