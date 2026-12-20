import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from uuid import uuid4

from codex_rc.central.release_notices import ReleaseNotices
from codex_rc.central import update_state


class ReleaseNoticesTests(unittest.IsolatedAsyncioTestCase):
    async def test_periods_off_and_manual(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for period, seconds in update_state.PERIODS.items():
                update_state.write(
                    directory,
                    "notice-settings.json",
                    dict(period=period, channel="stable", strategy="ignore", revision="fixture"),
                )
                n = ReleaseNotices(directory, "stable", "a" * 40)
                with patch.object(n, "fetch", return_value=["1.0.0"]) as fetch:
                    await n.check()
                    self.assertEqual(fetch.await_count, int(bool(seconds)))
                    if not seconds:
                        await n.check(str(uuid4()))
                        self.assertEqual(fetch.await_count, 1)
                        with self.assertRaises(BlockingIOError):
                            await n.check(str(uuid4()))
                    else:
                        self.assertAlmostEqual(n.next_check - n.checked, seconds, delta=601)
                    self.assertEqual(n.view()["strategy"], "ignore")

    async def test_bounded_checks_without_install_authority(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp) / "updates"
            notices = ReleaseNotices(directory, "stable", "a" * 40)
            with patch.object(notices, "fetch", return_value=["0.0.4", "1.0.0-rc"]) as fetch:
                await notices.check()
                await notices.check()
                self.assertEqual(fetch.await_count, 1)
            self.assertEqual(notices.view()["latest"], "0.0.4")
            self.assertFalse(notices.view()["installable"])
            self.assertFalse(directory.exists())
            notices = ReleaseNotices(directory, "preview", "a" * 40)
            with patch.object(notices, "fetch", return_value=["0.0.4", "1.0.0-rc"]):
                await notices.check()
            self.assertEqual(notices.view()["latest"], "1.0.0-rc")
            with patch.object(notices, "fetch", side_effect=OSError):
                await notices.check(str(uuid4()))
            self.assertTrue(notices.view()["error"])
            self.assertEqual(notices.view()["latest"], "1.0.0-rc")
            directory.mkdir(mode=0o700)
            update_state.write(directory, "policy.json", {"admins": [], "channel": "stable"})
            self.assertFalse(notices.available())
