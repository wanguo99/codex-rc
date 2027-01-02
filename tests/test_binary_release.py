"""An untrusted inbox can supply bytes but cannot select the deployment key or commands."""

import io
import json
import hashlib
import runpy
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

release = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/binary-release.py"))


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.public = self.root / "public.pem"
        self.key = self.root / "key"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", self.key], check=True)
        subprocess.run(["openssl", "pkey", "-in", self.key, "-pubout", "-out", self.public], check=True)
        self.public.chmod(0o600)
        self.old = dict(commit="a" * 40, schemaVersion=22, version="0.0.3-rc")
        self.web = dict(format=1, frontendSha256="d" * 64, currentIndexSha256="e" * 64)
        self.info = dict(
            commit="b" * 40, previousCommit=self.old["commit"], schemaVersion=22, version="0.0.3", **self.web
        )
        self.inspect = Mock(return_value=dict(self.info, sqliteVersion="3.54.1"))
        self.archive = self.root / release["ARCHIVE"]
        binary = b"synthetic"
        evidence = dict(
            resources=self.info,
            sqliteVersion="3.54.1",
            commit=self.info["commit"],
            trackedSourceModified=False,
            buildPlatform=dict(system="Linux", machine="x86_64"),
            packageSha256=hashlib.sha256(binary).hexdigest(),
            packageBytes=len(binary),
        )
        with tarfile.open(self.archive, "w:gz") as tar:
            for name in release["FILES"]:
                data = json.dumps(evidence).encode() if name == "evidence.json" else binary
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                tar.addfile(entry, io.BytesIO(data))
        release["sign"](self.root, self.key, "0.0.3")

    def prepare(self, *, allow_refresh=False):
        work = self.root / "private"
        work.mkdir()
        return release["prepare"](
            self.root, work, self.public, self.old, self.inspect, allow_refresh=allow_refresh
        )

    def test_untrusted_public_key_never_executes(self):
        self.public.chmod(0o660)
        with self.assertRaisesRegex(ValueError, "Unsafe release public key"):
            self.prepare()
        self.inspect.assert_not_called()

    def test_public_key_reader_rejects_links_and_oversized_files(self):
        link = self.root / "link"
        link.symlink_to(self.public)
        with self.assertRaises(ValueError):
            release["read_public_key"](link)
        self.public.write_bytes(b"x" * 16385)
        with self.assertRaises(ValueError):
            release["read_public_key"](self.public)

    def test_verified_private_copy(self):
        binary, commit = self.prepare()
        self.assertEqual(binary.read_bytes(), b"synthetic")
        self.assertEqual(commit, "b" * 40)
        self.inspect.assert_called_once_with(binary)

    def test_valid_signature_cannot_be_reused_in_another_publishers_inbox(self):
        publisher = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/publish-central.py"))
        bindings = self.root / "config/binary-publishers"
        bindings.mkdir(mode=0o700, parents=True)
        for name in ("alice", "bob"):
            inbox = self.root / name
            inbox.mkdir()
            source = bindings / (name + ".source")
            source.write_text(str(inbox))
            source.chmod(0o600)
            for item in ("ARCHIVE", "MANIFEST", "SIGNATURE"):
                shutil.copyfile(self.root / release[item], inbox / release[item])
        shutil.copy(self.public, bindings / "alice.pem")
        key = self.root / "other-key"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", key], check=True)
        subprocess.run(["openssl", "pkey", "-in", key, "-pubout", "-out", bindings / "bob.pem"], check=True)
        (bindings / "bob.pem").chmod(0o600)

        def verify(name):
            directory, public = publisher["artifact_binding"](self.root, name)
            with tempfile.TemporaryDirectory(dir=self.root) as work:
                return release["prepare"](directory, Path(work), public, self.old, self.inspect)[1]

        with self.assertRaises(subprocess.CalledProcessError):
            verify("bob")
        self.inspect.assert_not_called()
        self.assertEqual(verify("alice"), self.info["commit"])
        self.inspect.assert_called_once()

    def test_modified_signature_never_executes(self):
        (self.root / release["SIGNATURE"]).write_bytes(b"x" * 64)
        with self.assertRaises(subprocess.CalledProcessError):
            self.prepare()
        self.inspect.assert_not_called()

    def test_replaced_archive_never_executes(self):
        self.archive.write_bytes(b"fake")
        with self.assertRaises(ValueError):
            self.prepare()
        self.inspect.assert_not_called()

    def test_symlink_rejected(self):
        self.archive.unlink()
        self.archive.symlink_to(self.public)
        with self.assertRaises(OSError):
            self.prepare()
        self.inspect.assert_not_called()

    def test_wrong_base_rejected(self):
        self.old["commit"] = "c" * 40
        with self.assertRaises(ValueError):
            self.prepare()
        self.inspect.assert_not_called()

    def maintenance_build(self):
        self.old.update(self.web, commit="c" * 40, version="0.0.2", currentIndexSha256="f" * 64)

    def test_only_matching_signed_patch_with_a_packaged_web_can_refresh(self):
        self.maintenance_build()
        signed = release["verify_manifest"](self.root, self.public)
        mode = release["upgrade_mode"]
        self.assertEqual(mode(signed, self.old), "refresh")
        for change in (
            dict(version="0.0.1"),
            dict(version="0.0.3"),
            dict(version="0.0.4"),
            dict(version="0.0.2-rc.1"),
            dict(schemaVersion=23),
            dict(commit=signed["commit"]),
            dict(format=2),
            dict(frontendSha256=""),
            dict(currentIndexSha256="x" * 64),
        ):
            with self.subTest(change=change):
                self.assertIsNone(mode(signed, self.old | change))
        for target in ("0.1.3", "1.0.3", "0.0.3-rc"):
            with self.subTest(target=target):
                self.assertIsNone(mode(signed | dict(version=target), self.old))
        with self.assertRaisesRegex(ValueError, "Incompatible release"):
            self.prepare()
        self.inspect.assert_not_called()

    def test_refresh_still_binds_embedded_predecessor_to_signed_manifest(self):
        from unittest.mock import patch

        self.maintenance_build()
        # Even if the installed commit differs, the two descriptions of the
        # signed archive must agree on which Web build was retained.
        data = release["verify_manifest"](self.root, self.public)
        with (
            patch.dict(
                release["prepare"].__globals__, verify_manifest=lambda *_: data | dict(previous="d" * 40)
            ),
            self.assertRaisesRegex(ValueError, "Embedded release identity mismatch"),
        ):
            self.prepare(allow_refresh=True)

    def test_refresh_rejects_modified_archive_before_execution(self):
        self.maintenance_build()
        self.archive.write_bytes(b"replaced")
        with self.assertRaisesRegex(ValueError, "Archive digest mismatch"):
            self.prepare(allow_refresh=True)
        self.inspect.assert_not_called()

    def test_downgrade_rejected(self):
        self.old["version"] = "0.1.0"
        with self.assertRaises(ValueError):
            self.prepare()
        self.inspect.assert_not_called()

    def test_wrong_database_rejected(self):
        self.old["schemaVersion"] = 23
        with self.assertRaises(ValueError):
            self.prepare()
        self.inspect.assert_not_called()

    def test_unsafe_tar_member_rejected(self):
        with tarfile.open(self.archive, "w:gz") as tar:
            tar.addfile(tarfile.TarInfo("../escape"))
        with self.assertRaises(ValueError):
            release["unpack"](self.archive, self.root / "out")

    def test_worker_download_and_revocation_before_switch(self):
        self.exercise_worker(False)

    def test_signed_local_same_version_and_revocation_without_network(self):
        self.old["version"] = "0.0.3"
        self.exercise_worker(True)

    def test_manual_maintenance_update_from_github(self):
        self.maintenance_build()
        self.exercise_worker(False, refresh=True)

    def test_manual_maintenance_update_from_enrolled_publisher(self):
        self.maintenance_build()
        self.exercise_worker(True, refresh=True)

    def exercise_worker(self, local, *, refresh=False):
        from dataclasses import asdict
        from time import time
        import sqlite3
        from contextlib import closing
        from unittest.mock import patch

        worker = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/github-update.py"))
        state = worker["S"]
        publisher = worker["P"]
        directory = self.root / "state/central/updates"
        directory.mkdir(mode=0o700, parents=True)
        config = self.root / "config"
        config.mkdir()
        (config / "central.toml").write_text(f'config_dir = "{directory.parent}"')
        shutil.copy(self.public, config / "github-public.pem")
        actor = worker["W"]["WebIdentity"]("alice", "alice", "admin", "workspace", "device", time())
        policy = dict(admins=["alice", "bob"], channel="stable")
        if local:
            (config / "binary-source").write_text(str(self.root))
            (config / "binary-source").chmod(0o600)
            shutil.copy(self.public, config / "release-public.pem")
            policy.update(policyVersion=2, localPublisher="tester")
        state["write"](directory, "policy.json", policy)
        if local:
            state["save_preferences"](
                directory,
                True,
                actor,
                dict(period="daily", strategy="notify", channel="stable", revision=None),
                "initial",
            )
        with closing(sqlite3.connect(directory.parent / "central.sqlite3")) as db, db:
            db.executescript("""
            CREATE TABLE users(id,enabled,must_change_password,platform_role);
            INSERT INTO users VALUES('alice',1,0,'admin');
            CREATE TABLE memberships(user_id,workspace_id);
            INSERT INTO memberships VALUES('alice','workspace');
            CREATE TABLE devices(id,user_id,revoked_at);
            INSERT INTO devices VALUES('device','alice',NULL);
            CREATE TABLE web_sessions(device_id,user_id,expires_at,issued_at);
            """)
            db.execute(
                "INSERT INTO web_sessions VALUES('device','alice',?,?)", (time() + 3600, actor.issued_at)
            )

        def retrieve(tag, name, work, progress=None):
            self.assertFalse(local)
            self.assertEqual(tag, "0.0.3")
            shutil.copyfile(self.root / name, work / name)
            if progress:
                progress((work / name).stat().st_size)

        switched = []

        def publish(root, binary, commit, *args, gate, notify):
            self.assertEqual(binary.read_bytes(), b"synthetic")
            if revoke:
                state["write"](directory, "policy.json", dict(policy, admins=["bob"]))
            gate()
            switched.append(commit)

        def inspect(binary):
            return self.old if binary.name == "codex-rc" else self.inspect.return_value

        with (
            patch.dict(
                worker["tick"].__globals__,
                download=retrieve,
                releases=Mock(return_value=([], [])) if local else lambda *_: ([("0.0.3", False, True)], []),
            ),
            patch.dict(
                publisher,
                package_info=inspect,
                runtime_pid=lambda *a: "123",
                prop=lambda u, k: "123" if k == "MainPID" else "active",
                publish_binary=publish,
            ),
        ):
            worker["tick"](self.root)
            self.assertTrue(state["view"](directory)["installable"])
            self.assertEqual(state["view"](directory)["requiresRefresh"], refresh)
            if local:
                self.assertEqual(state["view"](directory)["localCommit"], self.info["commit"])
                with self.assertRaises(ValueError):
                    state["enqueue"](directory, actor, "install", "0.0.3", "bad")
                state["enqueue"](directory, actor, "install", self.info["commit"], "bound")
                with self.assertRaises(BlockingIOError):
                    state["save_preferences"](
                        directory, True, actor, dict(revision="initial", channel="preview"), "changed"
                    )
            for revoke in (True, False):
                state["write"](
                    directory,
                    "job.json",
                    dict(
                        action="install",
                        identity=asdict(actor),
                        state="queued",
                        target=self.info["commit"] if local else "0.0.3",
                    ),
                )
                if revoke:
                    with self.assertRaises(SystemExit):
                        worker["tick"](self.root)
                    self.assertFalse(switched)
                    state["write"](directory, "policy.json", policy)
                else:
                    worker["tick"](self.root)
                    self.assertEqual(switched, [self.info["commit"]])
                    self.assertEqual(state["view"](directory)["state"], "completed")
                    self.assertFalse(state["view"](directory)["requiresRefresh"])

            for revoke in (True, False):
                switched.clear()
                state["write"](directory, "policy.json", dict(policy, policyVersion=2))
                state["write"](
                    directory,
                    "managed-settings.json",
                    dict(
                        period="daily",
                        strategy="auto",
                        channel="stable",
                        owner="alice",
                        revision=str(revoke),
                        source="local" if local else "github",
                    ),
                )
                state["write"](directory, "cache.json", {})
                if refresh:
                    worker["tick"](self.root)
                    self.assertTrue(state["view"](directory)["requiresRefresh"])
                    self.assertFalse(switched)
                    self.assertFalse(state["read"](directory, "automatic-attempt.json"))
                    return
                if revoke:
                    with self.assertRaises(SystemExit):
                        worker["tick"](self.root)
                    self.assertFalse(switched)
                    self.assertEqual(state["view"](directory)["state"], "failed")
                    state["write"](directory, "policy.json", dict(policy, policyVersion=2))
                    state["write"](directory, "cache.json", {})
                    worker["tick"](self.root)
                    self.assertFalse(switched)
                else:
                    worker["tick"](self.root)
                    self.assertEqual(switched, [self.info["commit"]])
                    self.assertEqual(state["view"](directory)["state"], "completed")

    def test_owner_installs_two_web_admins_in_isolation(self):
        self.install_with_source(False)

    def test_owner_enrolls_only_a_bound_local_publisher(self):
        self.install_with_source(True)

    def install_with_source(self, local):
        import os
        import sqlite3
        from contextlib import closing
        from unittest.mock import patch

        installer = runpy.run_path(
            str(Path(__file__).resolve().parents[1] / "scripts/install-github-update.py")
        )
        for path in ("bin", "config", "state", "state/central"):
            (self.root / path).mkdir(mode=0o700)
        program = self.root / "codex-rc"
        program.write_text("#!/bin/sh\necho '" + json.dumps(self.info) + "'\n")
        program.chmod(0o700)
        with closing(sqlite3.connect(self.root / "state/central/central.sqlite3")) as db, db:
            db.executescript("""
                CREATE TABLE users(id, username, enabled, platform_role);
                INSERT INTO users VALUES('id-1','alice',1,'admin'),('id-2','bob',1,'admin');
            """)
        args = [
            "install",
            "--root",
            str(self.root),
            "--public-key",
            str(self.public),
            "--admin",
            "alice",
            "--admin",
            "bob",
        ]
        real_run = subprocess.run
        units = []

        def isolated_run(cmd, **kwargs):
            if cmd[0] == "systemctl":
                units.append(cmd)
                return
            return real_run(cmd, **kwargs)

        with (
            patch("sys.argv", args),
            patch.object(Path, "home", return_value=self.root),
            patch("subprocess.run", isolated_run),
            patch("os.umask"),
        ):
            if not os.geteuid():
                self.skipTest("owner-only installer refuses root")
            self.public.chmod(0o662)
            with patch("sys.stderr"), self.assertRaises(SystemExit):
                installer["main"]()
            self.assertFalse(units)
            self.assertFalse((self.root / "config/github-public.pem").exists())
            self.assertFalse((self.root / "state/central/updates").exists())
            self.public.chmod(0o600)
            if local:
                args.extend(["--local-publisher", "fixture"])
                with patch("sys.stderr"), self.assertRaises(SystemExit):
                    installer["main"]()
                self.assertFalse(units)
                directory = self.root / "config/binary-publishers"
                directory.mkdir(mode=0o700)
                binding = directory / "fixture.source"
                binding.write_text(str(self.root))
                binding.chmod(0o600)
                shutil.copy(self.public, directory / "fixture.pem")
            installer["main"]()
        self.assertEqual(len(units), 2)
        installed = runpy.run_path(str(self.root / "bin/github-update.py"))
        policy = installed["S"]["policy"](self.root / "state/central/updates")
        if local:
            self.assertEqual(policy.pop("localPublisher"), "fixture")
        self.assertEqual(policy, {"admins": ["id-1", "id-2"], "channel": "stable", "policyVersion": 2})
        self.assertEqual((self.root / "config/github-public.pem").read_bytes(), self.public.read_bytes())
