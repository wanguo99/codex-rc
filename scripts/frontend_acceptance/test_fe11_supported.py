"""A partial receipt may only name results that passed twice in an allowed browser."""

from unittest import TestCase

from fe11_supported import HISTORY, WORKSPACE, ordered, scope, supported


TAP = """TAP version 13
# Subtest: first
ok 1 - first
# Subtest: second
ok 2 - second # SKIP CDP
1..2
# tests 2
# suites 0
# pass 1
# fail 0
# cancelled 0
# skipped 1
# todo 0
"""


class SupportedTitlesTests(TestCase):
    def test_exact_scope(self):
        files = ["workspace/notifications.mjs", "workspace/session-selection.mjs"]
        for engine in ("firefox", "webkit"):
            self.assertEqual(scope(dict(suite="workspace", engine=engine, files=files))[0], WORKSPACE)
        composer = ["composer-prompts.test.mjs"]
        self.assertEqual(scope(dict(suite="history", engine="webkit", files=composer))[0], HISTORY)
        for name, engine, expected in (
            ("workspace", "chromium", files),
            ("workspace", "webkit", files[::-1]),
            ("workspace", "firefox", files[:1]),
            ("history", "firefox", composer),
            ("workspace", "webkit", composer),
        ):
            with self.assertRaises(ValueError):
                scope(dict(suite=name, engine=engine, files=expected))

    def test_incomplete_or_changed_run_rejected(self):
        def review(text):
            return supported(text, {"second": " CDP"}, ordered(["first", "second"]))

        self.assertEqual(review(TAP), ["first"])
        for change in (
            TAP + TAP,
            TAP.replace("first", "other"),
            TAP.replace("ok 1", "not ok 1"),
            TAP.replace("# skipped 1", "# skipped 0"),
            TAP.replace("# cancelled 0", "# cancelled 1"),
            TAP.replace("# pass 1", "# pass 0"),
            TAP.replace("ok 2", "ok 1"),
            TAP.replace("CDP", "timeout"),
            TAP.replace("# SKIP", "# TODO"),
            TAP.replace("ok 1 - first", "ok 1 - first # SKIP"),
            TAP + "Bail out!\n",
        ):
            with self.subTest(text=change), self.assertRaises(ValueError):
                review(change)
