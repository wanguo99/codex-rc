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

    @patch("codex_rc.central.release_notices.__version__", "0.0.3")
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

    async def test_atom_revalidation_and_stable_confirmation(self):
        import httpx

        web = update_state.RELEASE_WEB
        feed = b"""<feed xmlns="http://www.w3.org/2005/Atom">
            <entry><link rel="alternate" href="https://github.com/wanguo99/codex-rc/releases/tag/v2.0.0"/></entry>
            <entry><link rel="alternate" href="https://github.com/wanguo99/codex-rc/releases/tag/v3.0.0-rc.2"/></entry>
            </feed>"""
        calls = []

        def respond(req):
            calls.append(req.url.host)
            if str(req.url) == web + ".atom":
                if len(calls) > 1:
                    self.assertEqual(req.headers["If-None-Match"], "fixture")
                    return httpx.Response(304)
                return httpx.Response(200, content=feed, headers={"ETag": "fixture"})
            if req.method == "HEAD":
                self.assertEqual(str(req.url), web + "/latest")
                return httpx.Response(302, headers={"Location": web + "/tag/v1.0.0"})
            self.assertEqual(req.url.host, "api.github.com")
            return httpx.Response(
                200,
                json=[
                    dict(tag_name="v2.0.0", draft=False, prerelease=True),
                    dict(tag_name="v1.0.0", draft=False, prerelease=False),
                ],
            )

        client = httpx.AsyncClient
        with (
            TemporaryDirectory() as tmp,
            patch.object(
                httpx,
                "AsyncClient",
                side_effect=lambda **kw: client(transport=httpx.MockTransport(respond), **kw),
            ),
        ):
            n = ReleaseNotices(Path(tmp), "preview", "a" * 40)
            await n.check()
            self.assertEqual(n.latest, "3.0.0-rc.2")
            self.assertEqual(calls, ["github.com"])
            n.channel = "stable"
            await n.check(str(uuid4()))
            self.assertEqual(n.latest, "1.0.0")
            self.assertEqual(calls, ["github.com", "github.com", "github.com", "api.github.com"])
