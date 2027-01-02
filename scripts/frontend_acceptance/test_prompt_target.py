"""INT-007: reject the legacy turn query and any unrelated write."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from prompts_pair import PromptTarget
from rust_fixture import ACTIVE, SAVED


class PromptClock(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.target = PromptTarget(Path(directory.name))
        self.target.auth.append(True)
        self.target.paths.append(self.target.expected_path)
        self.target.frames.extend(
            {"method": method, "params": {"threadId": ACTIVE}}
            for method in ("thread/turns/list", "thread/items/list")
        )

    def test_startup_clock_is_a_bounded_read(self):
        page = {"threadId": SAVED, "sortDirection": "desc", "limit": 4, "deferImages": True}
        self.target.frames.append({"method": "thread/items/list", "params": page})
        for mode in ("python", "rust"):
            self.target.verify(mode)
            for change in ({"limit": 5}, {"deferImages": False}, {"threadId": "outside"}):
                self.target.frames[-1]["params"] = page | change
                with self.subTest(mode=mode, change=change), self.assertRaises(AssertionError):
                    self.target.verify(mode)
                self.target.frames[-1]["params"] = page

    def test_startup_does_not_authorize_other_operations(self):
        old = {"threadId": SAVED, "limit": 1, "itemsView": "notLoaded", "sortDirection": "desc"}
        for method in ("thread/turns/list", "thread/resume", "thread/start", "turn/start", "thread/archive"):
            self.target.frames.append({"method": method, "params": old})
            for mode in ("python", "rust"):
                with self.subTest(mode=mode, method=method), self.assertRaises(AssertionError):
                    self.target.verify(mode)
            self.target.frames.pop()
