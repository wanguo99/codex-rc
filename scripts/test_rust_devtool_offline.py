"""Offline adapter tests. No Docker daemon is required."""

import hashlib
import io
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

import rust_devtool_offline as adapter


FLAGS = [
    "create",
    "--init",
    "--pull=never",
    "--read-only",
    "--tmpfs",
    "/tmp:rw,exec,nosuid,nodev,mode=1777",
    "--network",
    "none",
]
PAYLOAD = ["sha256:" + "4" * 64, "bash", "-c", "echo --tmpfs", "--network", "bridge"]
CID = "a" * 64


def wait_for(path):
    deadline = time.monotonic() + 8
    while not path.exists():
        if time.monotonic() > deadline:
            raise AssertionError(f"Timed out waiting for {path.name}")
        time.sleep(0.02)


def fake_tool():
    """Leave the actual RC controller in a new session when the host exits."""
    import json

    controller = Path(__file__).resolve().parent / "build" / "_container.py"
    child = subprocess.Popen(
        [sys.executable, "-IB", controller, "."], stdin=subprocess.PIPE, start_new_session=True
    )

    def stop(number, _frame):
        # Make cancellation visible before the fixture can release docker create.
        child.stdin.close()
        Path("forwarded").write_text(str(number))
        os._exit(128 + number)

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, stop)
    child.stdin.write(json.dumps(FLAGS[1:] + PAYLOAD).encode() + b"\n")
    child.stdin.flush()
    child.wait(timeout=12)
    raise SystemExit("Expected a signal")


def fake_docker():
    args = sys.argv[1:]
    private = Path(os.environ["TMPDIR"])
    label = os.environ["RC_OFFLINE_LABEL"]
    (job,) = private.glob("job-*")
    assert job.is_dir() and (private / "docker").is_file()
    if args[0] == "create":
        assert args[1:3] == ["--label", label]
        assert f"type=bind,src={job},dst=/tmp" in args
        Path("label").write_text(label)
        Path("creating").touch()
        if os.environ["PHASE"] == "creating":
            wait_for(Path("resume"))
        print(CID)
    elif args == ["start", "--attach", CID]:
        Path("started").touch()
        wait_for(Path("removed"))
    elif args == ["rm", "--force", CID]:
        Path("removing").touch()
        wait_for(Path("resume"))
        assert job.is_dir() and (private / "docker").is_file()
        Path("removed").touch()
    elif args == ["ps", "--all", "--quiet", "--no-trunc", "--filter", "label=" + label]:
        assert Path("removed").exists() and Path("label").read_text() == label
        if not Path("pending").exists():
            Path("pending").touch()
            print(CID)
        else:
            Path("empty").touch()
    else:
        raise AssertionError("Unexpected Docker operation")


class OfflineAdapter(unittest.TestCase):
    def setUp(self):
        root = adapter.checked_root(
            Path(os.environ.get("RUST_TMPDIR") or os.environ.get("TMPDIR") or "/builder/RAN")
        )
        owned = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(owned.cleanup)
        self.root = Path(owned.name)

    def test_one_private_mount_per_disconnected_job(self):
        paths = set()
        for _ in range(2):
            result = adapter.adapt_create(FLAGS + PAYLOAD, self.root)
            self.assertEqual(result[:5], FLAGS[:4] + ["--mount"])
            self.assertEqual(result[6:], FLAGS[6:] + PAYLOAD)
            left, path, right = result[5].split(",")
            self.assertEqual((left, right), ("type=bind", "dst=/tmp"))
            fixed = Path(path.removeprefix("src="))
            self.assertEqual(fixed.parent, self.root)
            self.assertEqual(fixed.stat().st_mode & 0o777, 0o700)
            paths.add(fixed)
        self.assertEqual(len(paths), 2)

    def test_missing_guards_or_unrecognized_layout(self):
        for flags in (
            FLAGS[:-1] + ["bridge"],
            FLAGS + ["--net=host"],
            FLAGS + ["--label", "org.codex-rc.offline-run=other"],
            FLAGS + ["--label-file=other"],
            FLAGS + ["-lother"],
            FLAGS[1:],
            FLAGS[:2] + FLAGS[3:],
            FLAGS[:3] + FLAGS[4:],
            FLAGS[:4] + FLAGS[6:],
            FLAGS[:5] + ["/work"] + FLAGS[6:],
            FLAGS + FLAGS[4:6],
        ):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                adapter.adapt_create(flags + PAYLOAD, self.root)
        with self.assertRaises(ValueError):
            adapter.adapt_create(FLAGS + ["unfixed:latest"], self.root)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_no_host_tmp_or_indirect_root(self):
        link = self.root / "link"
        link.symlink_to(self.root, target_is_directory=True)
        for path in (Path("/tmp"), link, Path(".")):
            with self.assertRaises(ValueError):
                adapter.checked_root(path)

    def test_incomplete_status_and_cleanup_on_failure(self):
        def task(args, cwd, env, start_new_session):
            self.assertEqual(args[1:], ["build", "test", "-b", adapter.PROFILES["C"], "--jobs", "3"])
            self.assertTrue(start_new_session)
            self.assertEqual((env["OFFLINE"], env["RC_ONLINE_AUDIT"]), ("1", "0"))
            scratch = Path(env["TMPDIR"])
            self.assertEqual(scratch.parent, self.root)
            self.assertTrue((scratch / "docker").is_file())
            child = MagicMock()
            child.__enter__.return_value.wait.return_value = 2
            return child

        with (
            patch.object(adapter.shutil, "which", return_value="/usr/bin/true"),
            patch.object(adapter.subprocess, "Popen", side_effect=task),
            patch.object(adapter.subprocess, "run", side_effect=AssertionError("No containers created")),
            patch.object(adapter.os, "geteuid", return_value=1000),
        ):
            self.assertEqual(adapter.run("test", "C", 3, self.root), 2)
        self.assertEqual(list(self.root.iterdir()), [])

    def fixture(self, root, profile, phase):
        # The only programs on PATH are the private shim and the fake client.
        # The synthetic checkout also supplies its own pinned tool.
        scripts = Path(__file__).resolve().parent
        shim = root / "scripts" / "rust_devtool_offline.py"
        shim.parent.mkdir()
        shebang = f"#!{sys.executable} -IB\n"
        shim.write_text(shebang + Path(adapter.__file__).read_text().partition("\n")[2])
        for name, entry in (("devtool", "fake_tool"), ("docker", "fake_docker")):
            path = root / name
            path.write_text(
                shebang + f"import sys\nsys.path.insert(0, {str(scripts)!r})\n"
                f"from test_rust_devtool_offline import {entry}\n{entry}()\n"
            )
            path.chmod(0o700)
        digest = hashlib.sha256((root / "devtool").read_bytes()).hexdigest()
        driver = (
            "import sys; sys.path.insert(0, 'scripts'); import rust_devtool_offline as a; "
            f"a.TOOL = {digest!r}; a.os.geteuid = lambda: 1000; sys.exit(a.main())"
        )
        env = {key: str(root) for key in ("HOME", "TMPDIR", "RUST_TMPDIR", "TMP", "TEMP", "PATH")}
        env.update(PHASE=phase, LD_LIBRARY_PATH=os.environ.get("LD_LIBRARY_PATH", ""))
        return subprocess.Popen(
            [sys.executable, "-IB", "-c", driver, profile, "frontend"],
            cwd=root,
            env=env,
            start_new_session=True,
            stderr=subprocess.PIPE,
        )

    def test_interrupt_entry_or_group_waits_for_controller_and_removal(self):
        labels = set()
        for sig in (signal.SIGINT, signal.SIGTERM):
            for group, phase, profile in ((False, "creating", "A"), (True, "started", "C")):
                with self.subTest(sig=sig, group=group):
                    root = Path(tempfile.mkdtemp(dir=self.root))
                    with self.fixture(root, profile, phase) as process:
                        try:
                            wait_for(root / phase)
                            (os.killpg if group else os.kill)(process.pid, sig)
                            wait_for(root / "forwarded")
                            if phase == "started":
                                wait_for(root / "removing")
                            self.assertIsNone(process.poll())
                            self.assertFalse((root / "pending").exists())
                            (job,) = root.glob("rc-*/job-*")
                            self.assertTrue(job.is_dir())
                            # A second interruption during cleanup must not override the first.
                            process.send_signal(signal.SIGTERM if sig == signal.SIGINT else signal.SIGINT)
                        finally:
                            (root / "resume").touch()
                        _, error = process.communicate(timeout=12)
                    self.assertEqual(process.returncode, 128 + sig, error)
                    self.assertEqual((root / "forwarded").read_text(), str(int(sig)))
                    self.assertEqual((root / "started").exists(), phase == "started")
                    self.assertTrue((root / "empty").exists(), error)
                    self.assertFalse(list(root.glob("rc-*")))
                    label = (root / "label").read_text()
                    self.assertRegex(label, r"^org\.codex-rc\.offline-run=[0-9a-f]{32}$")
                    self.assertNotIn(label, labels)
                    labels.add(label)

    def test_unconfirmed_cleanup_blocks_both_success_and_audit_only_status(self):
        other = self.root / "rc-other"
        other.mkdir()
        cases = (
            (0, 1),
            (2, 1),
            (19, 19),
            (130, 130),
            (143, 143),
            (-signal.SIGINT, 130),
            (-signal.SIGTERM, 143),
        )
        for status, expected in cases:
            with self.subTest(status=status):
                with (
                    patch.object(adapter.shutil, "which", return_value="/usr/bin/true"),
                    patch.object(adapter.os, "geteuid", return_value=1000),
                    patch.object(adapter.subprocess, "Popen") as child,
                    patch.object(adapter, "drained", return_value=False) as check,
                    patch.object(adapter.sys, "stderr", new_callable=io.StringIO) as error,
                ):
                    child.return_value.__enter__.return_value.wait.return_value = status
                    self.assertEqual(adapter.run("test", "A", 2, self.root), expected)
                private, env = check.call_args.args
                self.assertIn(f"unconfirmed (Devtool status {status})", error.getvalue())
                self.assertIn(env["RC_OFFLINE_LABEL"], error.getvalue())
                self.assertTrue((private / "docker").is_file())
                self.assertTrue(other.is_dir())

    def test_controller_timeout_and_unconfirmed_container_queries(self):
        (self.root / "job-private").mkdir()
        env = {"RC_OFFLINE_DOCKER": "fixture", "RC_OFFLINE_LABEL": "run=1"}
        with (
            patch.object(adapter.os, "waitpid", return_value=(0, 0)),
            patch.object(adapter.time, "monotonic", side_effect=[0, 1, 99]),
            patch.object(adapter.subprocess, "run") as query,
        ):
            self.assertFalse(adapter.drained(self.root, env))
            query.assert_not_called()
        for reply in (
            subprocess.CompletedProcess([], 1, stdout=b""),
            subprocess.CompletedProcess([], 0, stdout=CID.encode()),
            subprocess.TimeoutExpired("fixture", 5),
            OSError("fixture"),
        ):
            with (
                self.subTest(reply=reply),
                patch.object(adapter.os, "waitpid", side_effect=ChildProcessError),
                patch.object(adapter.time, "monotonic", side_effect=[0, 1, 2, 99]),
                patch.object(adapter.time, "sleep"),
                patch.object(adapter.subprocess, "run", side_effect=[reply]) as query,
            ):
                self.assertFalse(adapter.drained(self.root, env))
                self.assertEqual(query.call_args.args[0][-2:], ["--filter", "label=run=1"])
                self.assertTrue((self.root / "job-private").is_dir())


if __name__ == "__main__":
    unittest.main()
