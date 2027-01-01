"""INT-072. Keep static resource failures, browser controls and identity reads distinct."""

import unittest

import asset_origin_results as result


def page(control=False):
    events = [[0, "document", "page", None], [1, "http", "H027", None, 200], [2, "http", "H028", None, 200]]
    if control:
        for serial, (label, code) in enumerate(result.MODES.items(), 4):
            path = ["favicon", None] if label == "favicon" else ["asset", result.BOOT]
            events.append([serial, "control", *path, label])
            if label != "favicon":
                events.append([serial, "failed", *path, code])
            events.append([serial, "cdpFailed", *path, serial, code, code == "ERR_ABORTED"])
            if code != "ERR_ABORTED":
                events.append([serial, "console", *path, "asset", "network", code])
                events.append([serial, "cdpError", *path, serial, code])
    return dict(
        touch=True,
        mode="control" if control else "fixture",
        round=1,
        login=True,
        writes=0,
        assets=17 if control else 14,
        ok=14,
        completed=14,
        aborted=3 if control else 0,
        phase="done",
        events=events,
    )


def verify(row):
    return result.validate(row, (row["mode"], 1, True), {result.BOOT})


class StaticOrigins(unittest.TestCase):
    def test_no_error_and_background_failures(self):
        self.assertEqual(verify(page())["exit"], 0)
        row = page()
        row["events"].append([3, "console", "asset", result.BOOT, "asset", "network", "ERR_CONNECTION_RESET"])
        self.assertEqual(verify(row)["exit"], 1)
        self.assertEqual(verify(dict(page(), completed=13))["exit"], 1)
        row = page(True)
        row["events"].insert(3, [3, "http", "api", None, 409])
        self.assertEqual(verify(row)["unexpected"], [[3, "http", "api", None, 409]])
        self.assertEqual(verify(row)["exit"], 1)

    def test_controls_require_exact_cdp_ids(self):
        self.assertEqual(verify(page(True))["exit"], 0)
        for target, field, value in (
            ("cdpError", 4, 45),
            ("cdpFailed", 6, False),
            ("console", 5, "aborted"),
            ("control", 4, "connectionreset"),
            ("failed", 3, "1" * 64),
        ):
            with self.subTest(target=target), self.assertRaises(ValueError):
                row = page(True)
                next(event for event in row["events"] if event[1] == target)[field] = value
                verify(row)

    def test_no_missing_controls_or_reused_initial_results(self):
        with self.assertRaises(ValueError):
            verify(dict(page(True), events=page()["events"]))
        with self.assertRaises(ValueError):
            verify(dict(page(), events=page(True)["events"]))
        with self.assertRaises(ValueError):
            verify(dict(page(), events=page()["events"][:-1]))
        with self.assertRaises(ValueError):
            verify(dict(page(), writes=False))

    def test_unsafe_or_unattested_content(self):
        for event in (
            [3, "console", "asset", "0" * 64, "asset", "network", "other"],
            [3, "console", "asset", result.BOOT, "asset", "network", "unfiltered"],
            [3, "http", "api", None, 200, "body"],
            [1, "document", "other", None],
        ):
            with self.subTest(event=event), self.assertRaises(ValueError):
                row = page()
                row["events"].append(event)
                verify(row)
