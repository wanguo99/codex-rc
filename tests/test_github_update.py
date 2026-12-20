"""Offline synthetic feed and updater authorization checks."""

import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

worker = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/github-update.py"))
globals_ = worker["tick"].__globals__
B = worker["B"]
S = worker["S"]


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.directory = self.root / "state/central/updates"
        self.directory.mkdir(parents=True, mode=0o700)
        self.policy = dict(admins=["a", "b"], channel="stable")
        S["write"](self.directory, "policy.json", self.policy)
        self.info = dict(commit="a" * 40, version="0.0.3-rc", schemaVersion=22)
        self.enterContext(patch.dict(worker["P"], package_info=lambda _: self.info))

    def test_semver(self):
        releases = ["0.0.3-rc", "0.0.3-rc.2", "0.0.3-rc.10", "0.0.3", "0.0.10", "1.0.0"]
        self.assertEqual(sorted(reversed(releases), key=B["version"]), releases)
        for bad in ["latest", "1.0.1/../../x", "1.0.0-rc.", "01.0.0"]:
            with self.assertRaises(ValueError):
                B["version"](bad)

    def test_cache_filter_and_revalidate(self):
        def item(tag, **kw):
            return dict(tag_name="v" + tag, assets=[], draft=kw.get("draft", False), prerelease=False)

        feed = [item("0.0.3-rc"), item("0.0.2"), item("1.0.0", draft=True), item("0.0.4-rc"), item("0.0.3")]
        with patch.dict(globals_, fetch=lambda *args, **kwargs: (feed, "tag")):
            worker["tick"](self.root)
        cache = S["read"](self.directory, "cache.json")
        self.assertEqual(cache["latest"], "0.0.3")
        self.assertFalse(cache["installable"])

        def unchanged(*args, etag):
            self.assertEqual(etag, "tag")
            return None, etag

        with patch.dict(globals_, fetch=unchanged):
            result = worker["discover"](cache, "preview", self.info, self.root / "no-key", self.root)
        self.assertEqual(result["latest"], "0.0.4-rc")
        with patch.dict(globals_, fetch=lambda *args, **kwargs: ([item("0.0.3-rc"), item("0.0.2")], None)):
            self.assertIsNone(
                worker["discover"]({}, "preview", self.info, self.root / "no-key", self.root)["latest"]
            )

    def test_failed_check_preserves_cache_and_backs_off(self):
        S["write"](self.directory, "cache.json", dict(latest="1.0.0", installable=True))
        for status in (403, 429):

            def offline(*args, **kwargs):
                raise HTTPError("fixture", status, "rate limit", {}, None)

            with patch.dict(globals_, fetch=offline), self.assertRaises(SystemExit):
                worker["tick"](self.root)
            cache = S["read"](self.directory, "cache.json")
            self.assertEqual(cache["latest"], "1.0.0")
            self.assertFalse(cache["installable"])
            self.assertGreater(cache["retryAt"], 0)
            cache.update(nextCheck=0, retryAt=0)
            S["write"](self.directory, "cache.json", cache)

    def test_interrupted_switch_does_not_replay(self):
        S["write"](self.directory, "job.json", dict(state="switching"))
        worker["tick"](self.root)
        self.assertEqual(S["read"](self.directory, "job.json")["state"], "interrupted")

    def test_redirect_boundaries(self):
        for url in (
            "http://release-assets.githubusercontent.com/x",
            "https://127.0.0.1/",
            "https://evil.invalid/x",
        ):
            with self.assertRaises(RuntimeError):
                worker["Redirect"]().redirect_request(None, None, 302, "", {}, url)

    def test_manual_check_never_installs_even_with_automatic_policy(self):
        from unittest.mock import Mock

        actor = worker["W"]["CentralIdentity"]("a", "fixture", "admin", "w", "d", 1)
        S["write"](self.directory, "policy.json", dict(self.policy, policyVersion=2))
        for period, strategy in [("off", "ignore"), ("daily", "auto")]:
            S["write"](
                self.directory,
                "managed-settings.json",
                dict(period=period, strategy=strategy, revision="test", channel="stable", owner="a"),
            )
            S["write"](self.directory, "job.json", {})
            discover = Mock(return_value=dict(installable=True, latest="0.1.0", manifestHash="fixture"))
            install = Mock()
            with patch.dict(globals_, authorize=lambda *_: actor, discover=discover, download=install):
                if period == "off":
                    worker["tick"](self.root)
                    discover.assert_not_called()
                S["enqueue"](self.directory, actor, "check", None, period)
                worker["tick"](self.root)
                discover.assert_called_once()
                install.assert_not_called()
                self.assertEqual(S["view"](self.directory)["state"], "completed")

    def test_manual_check_can_be_followed_immediately_by_install(self):
        actor = worker["W"]["CentralIdentity"]("a", "fixture", "admin", "w", "d", 1)
        S["enqueue"](self.directory, actor, "check", None, "check-1")
        status = S["read"](self.directory, "job.json")
        S["write"](self.directory, "job.json", dict(status, state="completed"))
        S["write"](self.directory, "cache.json", dict(latest="1.0.0", installable=True))
        with self.assertRaises(BlockingIOError):
            S["enqueue"](self.directory, actor, "check", None, "check-2")
        result = S["enqueue"](self.directory, actor, "install", "1.0.0", "install-1")
        self.assertEqual(result["state"], "queued")
