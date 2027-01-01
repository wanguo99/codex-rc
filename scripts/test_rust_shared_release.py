"""F24-079. Network-none, non-root fixtures. Never invoke sudo, visudo or a publisher."""

from contextlib import nullcontext
import fcntl
import hashlib
import os
from pathlib import Path
import runpy
import socket
import stat
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import rust_shared_release as release


OWNER = "rc_service"
ACCOUNTS = {OWNER: (31001, 32001), "build_a": (31002, 32002), "build_b": (31003, 32003)}
DIGEST = hashlib.sha256(release.FIXTURE_PROGRAM).hexdigest()
RULE = (
    b'build_a,build_b ALL=(rc_service) NOPASSWD: NOSETENV: /usr/local/sbin/codex-rc-rust-release "", '
    b"/usr/local/sbin/codex-rc-rust-release --check\n"
)


def snapshot(path):
    info = path.lstat()
    return (
        info.st_dev,
        info.st_ino,
        info.st_uid,
        info.st_gid,
        info.st_mode,
        info.st_mtime_ns,
        path.read_bytes(),
    )


class SharedRelease(unittest.TestCase):
    def setUp(self):
        self.assertNotEqual(os.geteuid(), 0)
        self.assertEqual({name for _, name in socket.if_nameindex()}, {"lo"})
        parent = Path(os.environ["TMPDIR"]).resolve(strict=True)
        self.assertFalse(parent.is_relative_to("/tmp"))
        private = tempfile.TemporaryDirectory(dir=parent)
        self.addCleanup(private.cleanup)
        self.prefix = Path(private.name)
        self.command = self.prefix / release.COMMAND[1:]
        self.rule = self.prefix / release.POLICY[1:]
        self.deployment = self.prefix / release.FIXTURE_ROOT[1:]
        self.program = self.deployment / "bin/rust-publish"
        self.forbidden = self.enterContext(patch("pwd.getpwnam", side_effect=AssertionError("NSS")))
        self.enterContext(patch("pwd.getpwuid", side_effect=AssertionError("NSS")))
        self.execve = self.enterContext(patch.object(os, "execve", side_effect=AssertionError("exec")))
        self.run = self.enterContext(
            patch.object(subprocess, "run", side_effect=AssertionError("subprocess"))
        )

    def tearDown(self):
        self.forbidden.assert_not_called()
        self.execve.assert_not_called()
        self.run.assert_not_called()

    def install(self, **kwargs):
        return release.rehearsal(self.prefix, **kwargs)

    def rejected(self, **kwargs):
        with self.assertRaises((ValueError, OSError)):
            self.install(**kwargs)

    def validate_with(self, validator):
        return release.provision(
            self.prefix, release.FIXTURE_ROOT, OWNER, ACCOUNTS, DIGEST, rehearsal=True, validate=validator
        )

    def files(self):
        return {path for path in self.prefix.rglob("*") if not path.is_dir()}

    def test_empty_prefix_exact_files_and_idempotence(self):
        self.rejected(verify=True)
        self.assertFalse(list(self.prefix.iterdir()))
        self.assertEqual(self.install(), 2)
        self.assertEqual(self.files(), {self.program, self.command, self.rule})
        self.assertEqual(self.rule.read_bytes(), RULE)
        self.assertEqual(self.program.read_bytes(), release.FIXTURE_PROGRAM)
        self.assertTrue(self.command.read_bytes().startswith(b"#!/usr/bin/python3 -ISB\n"))
        for path, mode in ((self.program, 0o700), (self.rule, 0o440), (self.command, 0o755)):
            info = path.lstat()
            self.assertEqual((info.st_uid, info.st_gid), (os.geteuid(), os.getegid()))
            self.assertEqual((stat.S_IMODE(info.st_mode), info.st_nlink), (mode, 1))
        previous = {path: snapshot(path) for path in self.files()}
        self.assertEqual(self.install(), 0)
        self.assertEqual(self.install(verify=True), 0)
        self.assertEqual({path: snapshot(path) for path in self.files()}, previous)

    def test_policy_rejection_before_and_after_install(self):
        for phase in ("candidate", "installed"):
            with self.subTest(phase=phase):
                with self.assertRaisesRegex(ValueError, "Simulated " + phase):
                    self.install(reject=phase)
                self.assertEqual(self.files(), {self.program})
        self.assertEqual(self.install(), 2)
        for existing, missing in ((self.command, self.rule), (self.rule, self.command)):
            missing.unlink()
            original = snapshot(existing)
            self.rejected(verify=True)
            self.assertFalse(missing.exists())
            self.rejected(reject="installed")
            self.assertEqual(snapshot(existing), original)
            self.assertEqual(self.files(), {self.program, existing})
            self.assertEqual(self.install(), 1)
        previous = {path: snapshot(path) for path in self.files()}
        self.rejected(reject="installed")
        self.assertEqual({path: snapshot(path) for path in self.files()}, previous)

    def test_existing_different_material_never_overwritten(self):
        self.install()
        for path, other in ((self.command, self.rule), (self.rule, self.command)):
            other.unlink()
            data, mode = path.read_bytes(), stat.S_IMODE(path.stat().st_mode)
            path.chmod(0o600)
            path.write_bytes(data[:-1] + b"!")
            path.chmod(mode)
            wrong = snapshot(path)
            self.rejected()
            self.assertEqual(snapshot(path), wrong)
            self.assertEqual(self.files(), {path, self.program})
            path.unlink()
            self.assertEqual(self.install(), 2)

    def test_program_is_required_and_pinned(self):
        self.install()
        self.rule.unlink()
        self.command.unlink()
        self.program.unlink()
        self.rejected()
        for bad in (b"", b"changed publisher\n"):
            self.program.write_bytes(bad)
            self.program.chmod(0o700)
            old = snapshot(self.program)
            self.rejected()
            self.assertEqual(snapshot(self.program), old)
            self.assertEqual(self.files(), {self.program})

    def test_forbidden_modes_and_ownership(self):
        self.install()
        for path, wrong in (
            (self.prefix, 0o755),
            (self.deployment, 0o750),
            (self.deployment / "bin", 0o770),
            (self.program, 0o600),
            (self.program, 0o1700),
            (self.command.parent, 0o775),
            (self.rule.parent, 0o777),
            (self.command, 0o775),
            (self.rule, 0o444),
            (self.rule, 0o400),
        ):
            with self.subTest(item=path.name, mode=wrong):
                mode = stat.S_IMODE(path.stat().st_mode)
                path.chmod(wrong)
                self.rejected()
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), wrong)
                path.chmod(mode)
        # No chown in an unprivileged fixture. Exercise the same inode checks
        # against deliberately different expected uid and gid values.
        for path in (self.command, self.rule, self.program, self.program.parent, self.deployment):
            info = path.lstat()
            for uid, gid in ((info.st_uid + 1, info.st_gid), (info.st_uid, info.st_gid + 1)):
                with self.assertRaisesRegex(ValueError, "ownership"):
                    release.metadata(info, (uid, gid), {stat.S_IMODE(info.st_mode)}, directory=path.is_dir())
        self.assertEqual(self.install(verify=True), 0)

    def test_no_links_special_files_or_redirected_parents(self):
        self.install()
        for path in (self.program, self.command, self.rule):
            backup = path.with_name("protected")
            path.rename(backup)
            for kind in ("soft", "dangling", "hard", "fifo", "directory"):
                with self.subTest(name=path.name, kind=kind):
                    if kind == "soft":
                        path.symlink_to(backup.name)
                    elif kind == "dangling":
                        path.symlink_to("missing")
                    elif kind == "hard":
                        path.hardlink_to(backup)
                    elif kind == "fifo":
                        os.mkfifo(path)
                    else:
                        path.mkdir()
                    old = snapshot(backup)
                    self.rejected()
                    self.assertEqual(snapshot(backup), old)
                    path.rmdir() if kind == "directory" else path.unlink()
            backup.rename(path)
        for path in (
            self.command.parent,
            self.rule.parent,
            self.program.parent,
            self.deployment,
            self.prefix / "srv",
        ):
            backup = path.with_name("held")
            path.rename(backup)
            path.symlink_to(backup.name, target_is_directory=True)
            self.rejected()
            self.assertTrue(path.is_symlink())
            path.unlink()
            backup.rename(path)
        self.assertEqual(self.install(verify=True), 0)

    def test_competing_writer_and_late_policy_failure(self):
        self.rejected(reject="candidate")

        def race(path):
            self.assertIsNotNone(path)
            self.rule.write_bytes(b"other writer")

        with self.assertRaises(FileExistsError):
            self.validate_with(race)
        self.assertEqual(self.files(), {self.program, self.rule})
        self.assertEqual(self.rule.read_bytes(), b"other writer")
        self.rule.unlink()

        def replaced(path):
            if path is None:
                self.rule.unlink()
                self.rule.write_bytes(b"replacement")
                raise RuntimeError("checker failed")

        with self.assertRaisesRegex(ValueError, "replacement retained"):
            self.validate_with(replaced)
        self.assertEqual(self.rule.read_bytes(), b"replacement")
        self.assertEqual(self.files(), {self.program, self.rule})

    def test_partial_failure_and_postcheck_detect_change(self):
        self.rejected(reject="candidate")

        def bad_stage(path):
            path.chmod(0o600)
            path.write_bytes(b"unrecognized")
            path.chmod(0o440)

        def changed_program(path):
            if path is None:
                self.program.write_bytes(b"replaced after policy validation")

        def interrupted(path):
            if path is None:
                self.assertEqual(self.files(), {self.command, self.rule, self.program})
                raise InterruptedError("interrupted full check")

        for test in (bad_stage, interrupted, changed_program):
            with self.assertRaises((ValueError, InterruptedError)):
                self.validate_with(test)
            self.assertEqual(self.files(), {self.program})

    def test_directory_lock_excludes_concurrent_installer(self):
        self.install()
        self.rule.unlink()
        fd = os.open(self.rule.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):
                self.install()
            self.assertFalse(self.rule.exists())
        finally:
            os.close(fd)
        self.assertEqual(self.install(), 1)

    def test_check_revalidates_all_ancestors_before_commit(self):
        self.rejected(reject="candidate")
        for path in (self.command.parent, self.prefix / "etc", self.prefix / "srv", self.deployment):
            mode = stat.S_IMODE(path.stat().st_mode)

            def change(candidate):
                if candidate is None:
                    path.chmod(0o777)

            try:
                with self.assertRaises(ValueError):
                    self.validate_with(change)
                self.assertEqual(self.files(), {self.program})
            finally:
                path.chmod(mode)

    def test_rehearsal_refuses_shared_directory_and_link(self):
        with self.assertRaises(ValueError):
            release.private_prefix(self.prefix.parent)
        target = self.prefix / "private"
        target.mkdir(mode=0o700)
        link = self.prefix / "redirect"
        link.symlink_to(target.name, target_is_directory=True)
        with self.assertRaises(ValueError):
            release.rehearsal(link)
        self.assertFalse(list(target.iterdir()))
        self.rejected()
        self.assertEqual({p.name for p in self.prefix.iterdir()}, {"private", "redirect"})

    def test_no_arbitrary_account_or_root_selection(self):
        for names in (
            "",
            "build_a,",
            ",build_a",
            "build_a,,build_b",
            "rc_service",
            "build_a,build_a",
            "-u",
            "%team",
            "bad name",
            "build_a\n",
            "build_a;other",
            "root",
            "ALL",
            "*",
        ):
            with self.subTest(names=names), self.assertRaises(ValueError):
                release.authorized(OWNER, names, ACCOUNTS.__getitem__)
        for ids in ((0, 33), (55, 0), (31001, 99), (True, 31), (-1, 10)):
            lookup = ACCOUNTS | {"peer": ids}
            with self.assertRaises(ValueError):
                release.authorized(OWNER, "peer", lookup.__getitem__)
        with self.assertRaises(KeyError):
            release.authorized(OWNER, "absent", ACCOUNTS.__getitem__)
        for path in (
            "",
            "/",
            "srv/site",
            "//srv/site",
            "/srv/../site",
            "/srv/./site",
            "/srv//site",
            "/srv/x y",
            "/srv/x\n",
        ):
            with self.assertRaises(ValueError):
                release.materials(OWNER, ACCOUNTS, path, DIGEST, active=False)
        for digest in ("", "f" * 63, "A" * 64, "g" * 64):
            with self.assertRaises(ValueError):
                release.materials(OWNER, ACCOUNTS, release.FIXTURE_ROOT, digest, active=False)
        self.assertFalse(list(self.prefix.iterdir()))

    def test_changed_authorization_not_applied_silently(self):
        self.install()
        previous = {path: snapshot(path) for path in self.files()}
        for acl in (
            {OWNER: ACCOUNTS[OWNER], "build_a": ACCOUNTS["build_a"]},
            ACCOUNTS | {"other": (31005, 32005)},
            ACCOUNTS | {"build_a": (31006, 32006)},
        ):
            with self.assertRaises(ValueError):
                release.provision(
                    self.prefix,
                    release.FIXTURE_ROOT,
                    OWNER,
                    acl,
                    DIGEST,
                    rehearsal=True,
                    validate=lambda _: self.fail("unexpected validation"),
                )
            self.assertEqual({path: snapshot(path) for path in self.files()}, previous)

    def launcher(self):
        self.install()
        command = runpy.run_path(str(self.command))
        self.assertEqual(
            command["CONFIG"], (OWNER, ACCOUNTS, release.COMMAND, release.FIXTURE_ROOT, DIGEST, False)
        )
        return command

    def test_generated_entry_is_self_contained_and_inert_in_rehearsal(self):
        script = self.launcher()
        with self.assertRaisesRegex(SystemExit, "refused"):
            runpy.run_path(str(self.command), run_name="__main__")
        with script["publisher"](
            self.deployment, (os.geteuid(), os.getegid()), DIGEST, prefix=self.prefix
        ) as (base, fd):
            self.assertTrue(os.path.samestat(os.fstat(base), self.deployment.stat()))
            self.assertTrue(os.path.samestat(os.fstat(fd), self.program.stat()))
            self.assertEqual(os.read(fd, 1024), release.FIXTURE_PROGRAM)
        active, policy = release.materials(OWNER, ACCOUNTS, release.FIXTURE_ROOT, DIGEST, active=True)
        self.assertEqual(policy, RULE)
        self.assertEqual(
            active, self.command.read_bytes().replace(b", False)\nif __name__", b", True)\nif __name__")
        )

    def test_private_handoff_has_fixed_cwd_argv_and_environment(self):
        # No real fds or account transitions. Record the owner leg in memory.
        script = self.launcher()
        launch = script["launch"]
        owner, accounts, command, root, digest, _ = script["CONFIG"]
        for args, action in (([], "publish"), (["--check"], "check")):
            system = Mock()
            system.getuid.return_value = system.geteuid.return_value = accounts[owner][0]
            system.environ = dict(
                SUDO_USER="build_b",
                SUDO_UID="31003",
                SUDO_GID="32003",
                SUDO_COMMAND=" ".join([command, *args]),
                SOURCE="untrusted",
                PATH="/unknown",
            )
            verified = Mock(return_value=nullcontext((501, 502)))
            with patch.dict(
                launch.__globals__,
                os=system,
                sys=SimpleNamespace(argv=[command, *args]),
                identity=accounts.__getitem__,
                publisher=verified,
            ):
                launch(owner, accounts, command, root, digest, True)
            verified.assert_called_once_with(Path(root), accounts[owner], DIGEST)
            system.fchdir.assert_called_once_with(501)
            system.execve.assert_called_once_with(
                502,
                ["/srv/codex-rc/bin/rust-publish", "build_b", action],
                {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
            )

    def test_owner_and_each_delegate_only_have_two_fixed_actions(self):
        decide = self.launcher()["dispatch"]
        uid = ACCOUNTS[OWNER][0]
        for args, action in (([], "publish"), (["--check"], "check")):
            extra = {"PATH": "/untrusted", "SOURCE": "untrusted", "USER": "other", "HOME": "ignored"}
            self.assertEqual(
                decide(OWNER, ACCOUNTS, release.COMMAND, uid, uid, args, extra, ACCOUNTS.__getitem__),
                ("owner", [OWNER, action]),
            )
            for delegate in ("build_a", "build_b"):
                number, group = ACCOUNTS[delegate]
                delegated = decide(
                    OWNER, ACCOUNTS, release.COMMAND, number, number, args, extra, ACCOUNTS.__getitem__
                )
                self.assertEqual(
                    delegated,
                    ("delegate", ["/usr/bin/sudo", "-n", "-H", "-u", OWNER, "--", release.COMMAND, *args]),
                )
                env = dict(
                    SUDO_USER=delegate,
                    SUDO_UID=str(number),
                    SUDO_GID=str(group),
                    SUDO_COMMAND=" ".join([release.COMMAND, *args]),
                )
                self.assertEqual(
                    decide(
                        OWNER, ACCOUNTS, release.COMMAND, uid, uid, args, extra | env, ACCOUNTS.__getitem__
                    ),
                    ("owner", [delegate, action]),
                )

    def test_unknown_actor_account_drift_and_extra_arguments_rejected(self):
        decide = self.launcher()["dispatch"]

        def reject(uid=31001, euid=None, args=None, env=None, table=ACCOUNTS):
            with self.assertRaises((ValueError, KeyError)):
                decide(
                    OWNER,
                    ACCOUNTS,
                    release.COMMAND,
                    uid,
                    uid if euid is None else euid,
                    args or [],
                    env or {},
                    table.__getitem__,
                )

        for uid in (0, -1, 31004):
            reject(uid)
        reject(31002, 31001)
        reject(31001, 0)
        for uid in (31001, 31002):
            for args in (
                ["publish"],
                ["check"],
                ["--root", "/other"],
                ["--caller", "build_b"],
                ["--migrate"],
                ["--check", "--check"],
                ["--check "],
                [""],
                ["--"],
                ["--check", "extra"],
            ):
                reject(uid, args=args)
            reject(uid, table=ACCOUNTS | {OWNER: (31999, 32001)})
        reject(31002, table=ACCOUNTS | {"build_a": (31002, 32999)})
        reject(31002, table={OWNER: ACCOUNTS[OWNER]})
        claims = dict(SUDO_USER="build_a", SUDO_UID="31002", SUDO_GID="32002", SUDO_COMMAND=release.COMMAND)
        reject(31003, env=claims)
        reject(env=claims, args=["--check"])
        reject(env=claims, table=ACCOUNTS | {"build_a": (31010, 32002)})
        for key in claims:
            reject(env={k: v for k, v in claims.items() if k != key})
        for patch_value in (
            {"SUDO_USER": OWNER},
            {"SUDO_USER": "unknown"},
            {"SUDO_USER": "build_b"},
            {"SUDO_UID": "0"},
            {"SUDO_GID": "0"},
            {"SUDO_COMMAND": release.COMMAND + " --migrate"},
        ):
            reject(env=claims | patch_value)

    def test_validator_uses_only_fixed_check_arguments_and_fails_closed(self):
        # Inspect argv through an in-process recorder. The outer test guard also
        # blocks any accidentally unmocked subprocess, including system tools.
        with patch.object(subprocess, "run") as recorder:
            recorder.return_value.returncode = 0
            release.check_policy(self.rule)
            release.check_policy(None)
            self.assertEqual(
                [call.args[0] for call in recorder.call_args_list],
                [["/usr/sbin/visudo", "-cf", str(self.rule)], ["/usr/sbin/visudo", "-c"]],
            )
            for call in recorder.call_args_list:
                self.assertFalse(call.kwargs.get("shell", False))
                self.assertEqual(call.kwargs["stdin"], subprocess.DEVNULL)
                self.assertEqual(set(call.kwargs["env"]), {"PATH", "LC_ALL"})
            recorder.return_value.returncode = 1
            for path in (None, self.rule):
                with self.assertRaisesRegex(ValueError, "policy rejected"):
                    release.check_policy(path)


if __name__ == "__main__":
    unittest.main()
