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

    def test_worker_accepts_older_login_and_rechecks_revocation_before_switch(self):
        from dataclasses import asdict
        from time import time
        from codex_rc.server.repository import StateRepository

        self.directory.parent.chmod(0o700)
        repo = StateRepository(self.directory.parent / "central.sqlite3")
        user = repo.bootstrap_admin("fixture-admin", "fixture-hash")
        S["write"](self.directory, "policy.json", dict(self.policy, admins=[user["id"]]))
        with patch("codex_rc.server.repository.time", return_value=time() - 3600):
            repo.issue(user["id"], "fixture-hash", "fixture-login", time() + 3600)
        actor = repo.identity("fixture-login")
        job = dict(identity=asdict(actor))
        self.assertEqual(worker["authorize"](self.directory, job, "stable").device_id, actor.device_id)
        repo.revoke(actor.user_id, actor.device_id)
        with self.assertRaisesRegex(RuntimeError, "Session changed"):
            worker["authorize"](self.directory, job, "stable")

    def test_download_progress_counts_written_bytes(self):
        from io import BytesIO
        from unittest.mock import Mock

        stream = BytesIO(b"a" * 262145)
        stream.status = 200
        stream.headers = {"Content-Length": "262145"}
        opener = Mock()
        opener.open.return_value = stream
        counts = []
        with patch.dict(globals_, build_opener=lambda *_: opener):
            worker["fetch"](worker["API"], 262145, self.root / "package", progress=counts.append)
        self.assertEqual(counts, [262144, 262145])

    def test_multi_source_selects_highest_installable_and_isolates_failures(self):
        from unittest.mock import Mock

        github = Mock()
        local = Mock()
        with (
            patch.dict(globals_, discover=github, discover_local=local),
            patch.dict(worker["P"], artifact_binding=lambda *_: (self.root, self.root)),
        ):

            def check(cache=None):
                return worker["discover_all"](
                    self.root, "fixture", cache or {}, "preview", self.info, self.root
                )

            github.return_value = dict(latest="0.0.4-rc.10", installable=True, pages=["page"])
            local.return_value = dict(latest="0.0.4-rc.2", installable=True, localCommit="b" * 40)
            self.assertEqual(check()["source"], "github")
            local.return_value["latest"] = "0.0.4"
            self.assertEqual(check()["source"], "local")
            local.return_value["latest"] = "0.0.4-rc.10"
            self.assertEqual(check()["source"], "github")
            github.return_value["installable"] = False
            self.assertEqual(check()["source"], "local")
            github.side_effect = HTTPError("fixture", 429, "limit", {}, None)
            offer = check()
            self.assertEqual(offer["source"], "local")
            github.reset_mock()
            self.assertTrue(check(offer)["installable"])
            github.assert_not_called()
            github.side_effect = None
            github.return_value["installable"] = True
            local.side_effect = ValueError("invalid signature")
            self.assertEqual(check()["source"], "github")
            github.side_effect = OSError()
            with self.assertRaises(OSError):
                check()

    def test_unenrolled_local_offer_is_never_installable(self):
        S["write"](self.directory, "cache.json", dict(source="local", localCommit="b" * 40, installable=True))
        self.assertFalse(S["view"](self.directory)["installable"])

    def test_semver(self):
        releases = ["0.0.3-rc", "0.0.3-rc.2", "0.0.3-rc.10", "0.0.3", "0.0.10", "1.0.0"]
        self.assertEqual(sorted(reversed(releases), key=B["version"]), releases)
        for bad in ["latest", "1.0.1/../../x", "1.0.0-rc.", "01.0.0"]:
            with self.assertRaises(ValueError):
                B["version"](bad)

    def test_atom_fixed_links_and_channel(self):
        feed = b"""<feed xmlns="http://www.w3.org/2005/Atom">
        <entry><link rel="alternate" href="https://github.com/wanguo99/codex-rc/releases/tag/v1.0.0-rc.10"/></entry>
        <entry><link rel="alternate" href="https://github.com/wanguo99/codex-rc/releases/tag/v1.0.0-rc.2"/></entry>
        <entry><link rel="alternate" href="https://github.com/wanguo99/codex-rc/releases/tag/v0.0.2"/></entry>
        <entry><link rel="alternate" href="https://example.invalid/releases/tag/v9.0.0"/></entry>
        </feed>"""
        from unittest.mock import Mock

        fetch = Mock(return_value=(feed, "atom-etag"))
        with patch.dict(globals_, fetch=fetch):
            result = worker["discover"]({}, "preview", self.info, self.root / "missing", self.root)
            self.assertEqual(result["latest"], "1.0.0-rc.10")
            fetch.return_value = (None, "atom-etag")
            self.assertIsNone(
                worker["discover"](result, "stable", self.info, self.root / "missing", self.root)["latest"]
            )
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(fetch.call_args.args[0], S["RELEASE_WEB"] + ".atom")
            self.assertEqual(fetch.call_args.kwargs["etag"], "atom-etag")
        for malformed in (b"<feed/>", b"<!DOCTYPE feed>" + feed, feed[:60]):
            with self.assertRaises(ValueError):
                S["atom_versions"](malformed)

    def test_stable_atom_must_match_latest_and_offer_verified_archive(self):
        from unittest.mock import Mock

        web = S["RELEASE_WEB"]
        tag = "1.0.0"
        raw = f'<feed xmlns="http://www.w3.org/2005/Atom"><entry><link rel="alternate" href="{web}/tag/v{tag}"/></entry></feed>'.encode()
        current = dict(
            version=tag, commit="b" * 40, previous=self.info["commit"], schema=self.info["schemaVersion"]
        )

        def fetch(url, limit, destination=None, **kwargs):
            self.assertTrue(url.startswith(web))
            if destination is None:
                return raw, None
            destination.write_bytes(b"fixture")

        with (
            patch.dict(
                globals_,
                fetch=fetch,
                redirect_location=Mock(
                    side_effect=[web + "/tag/v1.0.0", "https://release-assets.githubusercontent.com/archive"]
                ),
            ),
            patch.dict(B, verify_manifest=lambda *_: current),
        ):
            offer = worker["discover"]({}, "stable", self.info, self.root, self.root)
            self.assertTrue(offer["installable"])
            self.assertEqual(offer["latest"], tag)
        with patch.dict(
            globals_,
            fetch=fetch,
            redirect_location=lambda _: web + "/tag/v0.0.2",
            api_releases=Mock(return_value=([], [])),
        ):
            self.assertEqual(worker["releases"]({}, "stable", self.info), ([], []))

    def test_invalid_manifest_never_retried_through_api(self):
        from unittest.mock import Mock

        def retrieve(tag, name, folder):
            (folder / name).write_bytes(b"invalid")

        api = Mock()
        with (
            patch.dict(
                globals_,
                releases=lambda *_: ([("1.0.0", False, None)], []),
                download=retrieve,
                api_releases=api,
            ),
            patch.dict(B, verify_manifest=Mock(side_effect=ValueError("signature"))),
        ):
            with self.assertRaisesRegex(ValueError, "signature"):
                worker["discover"]({}, "preview", self.info, self.root, self.root)
            api.assert_not_called()

    def test_direct_asset_and_partial_transport_fallback(self):
        tag = "1.0.0"
        name = B["MANIFEST"]

        def direct(url, limit, destination, **kwargs):
            self.assertEqual(url, S["RELEASE_WEB"] + "/download/v1.0.0/" + name)
            destination.write_bytes(b"direct")

        with patch.dict(globals_, fetch=direct):
            worker["download"](tag, name, self.root)
        self.assertEqual((self.root / name).read_bytes(), b"direct")
        (self.root / name).unlink()

        def partial(url, limit, destination, **kwargs):
            if url.startswith(worker["API"]):
                with destination.open("xb") as f:
                    f.write(b"complete")
            else:
                destination.write_bytes(b"partial")
                raise TimeoutError

        with patch.dict(globals_, fetch=partial, asset_ids=lambda tag: {name: 42}):
            worker["download"](tag, name, self.root)
        self.assertEqual((self.root / name).read_bytes(), b"complete")
        self.assertEqual([p.name for p in self.root.glob("*.part")], [])

    def test_cache_filter_and_revalidate(self):
        def item(tag, **kw):
            return dict(tag_name="v" + tag, assets=[], draft=kw.get("draft", False), prerelease=False)

        feed = [item("0.0.3-rc"), item("0.0.2"), item("1.0.0", draft=True), item("0.0.4-rc"), item("0.0.3")]
        with patch.dict(globals_, fetch=lambda *args, **kwargs: (feed, "tag")):
            worker["tick"](self.root)
        cache = S["read"](self.directory, "cache.json")
        self.assertEqual(cache["latest"], "0.0.3")
        self.assertFalse(cache["installable"])

        def unchanged(url, *args, etag):
            if not url.startswith(worker["API"]):
                raise TimeoutError
            self.assertEqual(etag, "tag")
            return None, etag

        with patch.dict(globals_, fetch=unchanged):
            result = worker["discover"](cache, "preview", self.info, self.root / "no-key", self.root)
        self.assertEqual(result["latest"], "0.0.4-rc")
        with patch.dict(globals_, fetch=lambda *args, **kwargs: ([item("0.0.3-rc"), item("0.0.2")], None)):
            self.assertIsNone(
                worker["discover"]({}, "preview", self.info, self.root / "no-key", self.root)["latest"]
            )

    def test_rate_limit_honors_server_deadline(self):
        with patch.object(worker["time"], "time", return_value=100):
            for headers in ({"Retry-After": "20"}, {"X-RateLimit-Reset": "120"}):
                self.assertEqual(
                    worker["github_retry_at"](HTTPError("fixture", 429, "limit", headers, None)), 120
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

        actor = worker["W"]["WebIdentity"]("a", "fixture", "admin", "w", "d", 1)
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
        actor = worker["W"]["WebIdentity"]("a", "fixture", "admin", "w", "d", 1)
        S["enqueue"](self.directory, actor, "check", None, "check-1")
        status = S["read"](self.directory, "job.json")
        S["write"](self.directory, "job.json", dict(status, state="completed"))
        S["write"](self.directory, "cache.json", dict(latest="1.0.0", installable=True))
        self.assertTrue(S["enqueue"](self.directory, actor, "check", None, "check-2")[1])
        self.assertFalse(S["enqueue"](self.directory, actor, "check", None, "check-2")[1])
        with self.assertRaises(BlockingIOError):
            S["enqueue"](self.directory, actor, "check", None, "check-3")
        S["write"](self.directory, "job.json", dict(status, state="completed", id="check-2"))
        result, created = S["enqueue"](self.directory, actor, "install", "1.0.0", "install-1")
        self.assertTrue(created)
        self.assertEqual(result["state"], "queued")

    def test_install_discards_download_and_only_commits_after_health_check(self):
        self.exercise_health_check(refresh=False)

    def test_manual_patch_rolls_back_to_actual_maintenance_binary(self):
        self.info.update(version="0.0.5", format=1, frontendSha256="e" * 64, currentIndexSha256="d" * 64)
        self.exercise_health_check(refresh=True)

    def exercise_health_check(self, *, refresh):
        import time
        from contextlib import nullcontext
        from unittest.mock import Mock

        actor = worker["W"]["WebIdentity"]("a", "fixture", "admin", "w", "d", 1)
        config = self.root / "config/central.toml"
        config.parent.mkdir()
        config.write_text(f'config_dir = "{self.directory.parent}"')
        binary = self.root / "codex-rc"
        publisher = worker["P"]
        tag = "0.0.6" if refresh else "1.0.0"
        for fail in (True, False):
            with self.subTest(fail=fail):
                binary.write_bytes(b"old")
                S["write"](self.directory, "job.json", {})
                S["write"](
                    self.directory,
                    "cache.json",
                    dict(
                        latest=tag,
                        installable=True,
                        requiresRefresh=refresh,
                        currentCommit=self.info["commit"],
                        channel="stable",
                        checkedAt=time.time(),
                        manifestHash="fixture",
                    ),
                )
                S["enqueue"](self.directory, actor, "install", tag, "install-1")
                downloads = []

                def download(tag, name, work, progress=None):
                    if name == B["ARCHIVE"]:
                        progress(2)
                        view = S["view"](self.directory)
                        self.assertEqual(
                            (view["installPhase"], view["downloadedBytes"], view["totalBytes"]),
                            ("downloading", 2, 3),
                        )
                        progress(3)
                    downloads.append(work / name)
                    downloads[-1].write_bytes(b"new")

                def prepare(work, *_, allow_refresh):
                    self.assertEqual(allow_refresh, refresh)
                    self.assertEqual(S["view"](self.directory)["installPhase"], "verifying")
                    return work / B["ARCHIVE"], "b" * 40

                checks = []

                def ready(*_):
                    self.assertEqual(S["view"](self.directory)["installPhase"], "restarting")
                    checks.append(binary.read_bytes())
                    if checks == [b"new"]:
                        self.assertEqual((self.root / "codex-rc.old").read_bytes(), b"old")
                        if fail:
                            raise RuntimeError("unhealthy")

                hooks = dict(
                    prop=lambda _, key: "active" if key == "ActiveState" else "123",
                    runtime_pid=lambda *_: 123,
                    package_info=lambda _: self.info,
                    state_check=lambda *a, **kw: 22,
                    config_command=Mock(),
                    service=Mock(),
                    backup=lambda *_: Path("snapshot"),
                    wait_ready=ready,
                )
                with (
                    patch.dict(globals_, authorize=lambda *_: actor, download=download),
                    patch.dict(
                        B,
                        digest=lambda _: "fixture",
                        verify_manifest=Mock(
                            return_value=dict(
                                size=3,
                                version=tag,
                                commit="b" * 40,
                                previous="c" * 40 if refresh else self.info["commit"],
                                schema=22,
                            )
                        ),
                        prepare=prepare,
                    ),
                    patch.dict(publisher, hooks),
                    patch.dict(publisher["publish_binary"].__globals__, hooks),
                    self.assertRaises(SystemExit) if fail else nullcontext(),
                ):
                    worker["tick"](self.root)
                self.assertEqual(checks, [b"new", b"old"] if fail else [b"new"])
                self.assertEqual(binary.read_bytes(), b"old" if fail else b"new")
                self.assertEqual(S["view"](self.directory)["state"], "rolledBack" if fail else "completed")
                self.assertIsNone(S["view"](self.directory)["installPhase"])
                self.assertIsNone(S["view"](self.directory)["downloadedBytes"])
                self.assertEqual(len(downloads), 3)
                self.assertFalse(downloads[-1].parent.exists())
                publisher["assert_no_transaction"](self.root)

    def test_download_uses_fixed_repository_and_numeric_asset_id(self):
        from unittest.mock import Mock

        tag = "1.2.3"
        asset = dict(name=B["MANIFEST"], id=42, url="https://example.invalid/not-trusted")
        data = dict(
            tag_name="v" + tag,
            draft=False,
            assets=[asset, dict(name=B["ARCHIVE"], id=43), dict(name=B["SIGNATURE"], id=44)],
        )
        fetch = Mock(side_effect=[TimeoutError(), (data, None), None])
        with patch.dict(globals_, fetch=fetch):
            worker["download"](tag, B["MANIFEST"], self.root)
        self.assertEqual(fetch.call_args_list[1].args[0], worker["API"] + "/tags/v1.2.3")
        self.assertEqual(
            fetch.call_args.args, (worker["API"] + "/assets/42", 16384, self.root / B["MANIFEST"])
        )

    def test_download_rejects_mismatched_draft_duplicate_or_invalid_asset(self):
        asset = dict(name=B["MANIFEST"], id=42)
        for change in (
            dict(tag_name="v1.0.1"),
            dict(draft=True),
            dict(assets=[asset, asset]),
            dict(assets=[dict(asset, id="../archive")]),
            dict(assets=[]),
        ):
            data = dict(tag_name="v1.0.0", draft=False, assets=[asset]) | change

            def api_only(url, *args, **kwargs):
                if not url.startswith(worker["API"]):
                    raise TimeoutError
                return data, None

            with patch.dict(globals_, fetch=api_only), self.assertRaises(RuntimeError):
                worker["download"]("1.0.0", B["MANIFEST"], self.root)
