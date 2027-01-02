"""Keep the directory owner barrier and historical control independently replayable."""

import subprocess
from unittest import TestCase
from unittest.mock import patch

import upload_018_owner as diagnostic


class DirectoryOwner(TestCase):
    def test_only_selected_barrier_moves(self):
        original = diagnostic.paths.fixtures()[diagnostic.paths.PAIR]
        for old in (False, True):
            text = diagnostic.fixtures(observe=old)[diagnostic.paths.PAIR]
            self.assertEqual(b"gate.ownership.heldAt =" in text, old)
            self.assertEqual(b"arm && started === scope.index" in text, not old)
            self.assertEqual(b"arm && original && row" in text, old)
            self.assertEqual(text.count(b"await older"), 1)
            self.assertEqual(text.count(b"await more.waitFor()"), original.count(b"await more.waitFor()"))
            subprocess.run(["node", "--check", "--input-type=module"], input=text, check=True)

    def test_refresh_and_stale_selection_cannot_replace_second_read(self):
        reads = [[0, 1, 0, True], [1, 1, 1, True]]
        page = dict(owner=dict(reads=reads, refreshes=3), transport=dict(held=1))
        with patch.object(diagnostic.paths, "matches", return_value=True):

            def check():
                return diagnostic.matches("afterFirst", page, {})

            self.assertTrue(check())
            page["owner"].update(started=2, heldAt=1)
            self.assertFalse(check())
            page["owner"]["heldAt"] = 2
            self.assertTrue(check())
            for wrong in (reads[:1], [reads[0], [1, 1, 1, False]], [reads[0], [1, 2, 1, True]]):
                page["owner"]["reads"] = wrong
                self.assertFalse(check())
        with patch.object(diagnostic.paths, "observations", return_value={}):
            with self.assertRaisesRegex(ValueError, "Unexpected directory owner"):
                diagnostic.observations(
                    dict(owner=dict(reads=reads, refreshes=3, raw="private")), "C", "afterFirst"
                )
