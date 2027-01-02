"""INT-078. Guard diagnostic order, non-product attribution and unchanged pairing assertions."""

import unittest

from batch import BE, ROOT, git, read_pins
import input_route_origin_results as reader

STEPS = [
    "EVENT " + s
    for s in (
        "prefix delayed H086-installed H067-held H086-entered H086-returned "
        "H086-expiring H086-expired H067-continue H086-200"
    ).split()
]
GOOD = [*STEPS, "EVENT H067-continued", "EVENT H101-installed", "EVENT H067-200"]
COLLISION = [
    *STEPS,
    "EVENT H067-already-handled",
    reader.ERROR,
    "    at scripts/rust_input_browser.mjs:57:30",
    "    at scripts/input_route_origin.mjs:30:15 {",
    'File "test_rust_input_browser.py", line 107, in run',
    'File "test_rust_input_browser.py", line 61, in browser',
    reader.LAST,
]


class InputRoute(unittest.TestCase):
    def test_wrong_frame_cannot_reproduce(self):
        self.assertEqual(reader.collision(COLLISION)["Rust"], "not-run")
        for bad in (
            COLLISION[:-1],
            [*COLLISION[:2], "EVENT H101-installed", *COLLISION[2:]],
            [reader.prior.PASS[0], *COLLISION],
            [s.replace("57:30", "55:24") for s in COLLISION],
        ):
            with self.assertRaises(ValueError):
                reader.collision(bad)

    def test_missing_repeated_extra_and_disordered(self):
        reader.events(GOOD, False)
        for bad in (
            GOOD[:-1],
            GOOD + GOOD[:1],
            GOOD + ["EVENT extra"],
            GOOD[:6] + list(reversed(GOOD[6:9])) + GOOD[9:],
        ):
            with self.assertRaises(ValueError):
                reader.events(bad, False)

    def test_two_services_and_independent_controls(self):
        python, rust = reader.prior.PASS
        finish = reader.prior.FINISH
        paired = [*GOOD, python, *GOOD, rust, finish]
        self.assertEqual(reader.success(paired, True, True)["Rust"], "passed")
        self.assertEqual(reader.success([*GOOD, python], True, False)["Rust"], "not-run")
        for bad, held in (
            (paired, False),
            (paired[:-1], True),
            ([*GOOD, python, rust, finish], True),
            ([rust, python, finish], False),
            ([python, python, rust, finish], False),
        ):
            with self.assertRaises(ValueError):
                reader.success(bad, held, True)

    def test_only_expected_lines_change(self):
        raw = git(ROOT, "show", read_pins(reader.pair.service.PINS)[BE] + ":scripts/rust_input_browser.mjs")
        for changed, expected in (
            (reader.driver.script(raw, "predicate"), [48]),
            (reader.driver.script(raw, "exact"), [48, 95]),
            (reader.pair.adapt(raw, False), [91, 95]),
            (reader.pair.adapt(raw, True), [48, 91, 95]),
        ):
            delta = [
                n
                for n, (a, b) in enumerate(zip(raw.splitlines(), changed.splitlines(), strict=True), 1)
                if a != b
            ]
            self.assertEqual(delta, expected)
            with self.assertRaises(ValueError):
                reader.pair.adapt(changed, False)
