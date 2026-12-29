"""Exercise the task lifetime with a synthetic Docker CLI. No daemon is contacted."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from scripts.build import _container
from scripts.build.containers import _supervise

ROOT = Path(__file__).resolve().parents[2]
CID = "a" * 64
OTHER = "b" * 64


class ContainerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cid = self.root / "id"

    def test_invalid_or_failed_create_never_uses_a_stale_id(self):
        self.cid.write_text(OTHER)
        with (
            patch.object(_container, "cancelled", return_value=False),
            patch.object(_container.subprocess, "run") as docker,
            patch.object(_container.subprocess, "Popen") as start,
        ):
            docker.return_value = subprocess.CompletedProcess([], 19, stdout=CID.encode())
            self.assertEqual(_container.execute([], self.cid), 19)
            docker.return_value = subprocess.CompletedProcess([], 0, stdout=b"bad")
            with self.assertRaisesRegex(SystemExit, "invalid container ID"):
                _container.execute([], self.cid)
            self.assertEqual(docker.call_count, 2)
            start.assert_not_called()

    def test_cancellation_during_create_removes_only_returned_id_and_retries(self):
        self.cid.write_text(OTHER)
        with (
            patch.object(_container, "cancelled", side_effect=[False, True]),
            patch.object(_container.subprocess, "run") as docker,
            patch.object(_container.subprocess, "Popen") as start,
        ):
            docker.side_effect = [
                subprocess.CompletedProcess([], 0, stdout=CID.encode() + b"\n"),
                subprocess.TimeoutExpired("docker", 5),
                subprocess.CompletedProcess([], 0),
            ]
            self.assertEqual(_container.execute([], self.cid), 130)
            start.assert_not_called()
            self.assertEqual(
                [call.args[0] for call in docker.call_args_list[1:]], [["docker", "rm", "--force", CID]] * 2
            )
            self.assertEqual(self.cid.read_text(), OTHER)

    def fake_cli(self, action):
        # PATH contains only the fixture, even in a checkout with real Docker access.
        path = self.root / "docker"
        path.write_text(
            f"""#!/bin/sh
set -eu
cd "${{0%/*}}"
case "$1" in
  create) echo {CID} ;;
  start)
    echo "$*" > started
    {action}
    ;;
  rm) echo "$*" > removed ;;
  *) exit 111 ;;
esac
"""
        )
        path.chmod(0o700)

    def test_command_status_and_private_command(self):
        self.fake_cli("exit 29")
        with patch.dict(os.environ, PATH=str(self.root)):
            with self.assertRaises(subprocess.CalledProcessError) as error:
                _supervise(["private-fixture"], self.root)
        self.assertEqual(error.exception.returncode, 29)
        self.assertNotIn("private-fixture", str(error.exception))
        self.assertEqual((self.root / "removed").read_text().strip(), "rm --force " + CID)

    def wait_for(self, name):
        file = self.root / name
        end = time.monotonic() + 8
        while time.monotonic() < end:
            if file.is_file() and (text := file.read_text().strip()):
                return text
            time.sleep(0.05)
        self.fail(f"Timed out waiting for {name}")

    def test_interrupt_and_abrupt_parent_exit(self):
        self.fake_cli("n=100; while [ ! -f removed ] && [ $n -gt 0 ]; do /bin/sleep 0.1; n=$((n-1)); done")
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
            with self.subTest(sig=sig):
                for name in ("started", "removed"):
                    (self.root / name).unlink(missing_ok=True)
                code = (
                    "from scripts.build.containers import _supervise; import sys; _supervise([], sys.argv[1])"
                )
                with subprocess.Popen(
                    [sys.executable, "-EsB", "-c", code, self.root],
                    env={"PATH": str(self.root)},
                    cwd=ROOT,
                    start_new_session=True,
                ) as host:
                    self.assertEqual(self.wait_for("started"), "start --attach " + CID)
                    (cid,) = self.root.glob("tmp*/id")
                    self.assertEqual(cid.read_text(), CID)
                    cid.write_text(OTHER)
                    os.killpg(host.pid, sig)
                    self.assertEqual(host.wait(timeout=8), -sig if sig == signal.SIGKILL else 128 + sig)
                    self.assertEqual(self.wait_for("removed"), "rm --force " + CID)
                    deadline = time.monotonic() + 4
                    while cid.exists() and time.monotonic() < deadline:
                        time.sleep(0.05)
                    self.assertFalse(cid.exists())
