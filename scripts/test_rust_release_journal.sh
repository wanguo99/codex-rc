#!/bin/sh
# F24-078. In the non-root, read-only --network none Rust builder, bind
# ONE executable copy of this fixture read-only at /work/synthetic.sh,
# /usr/bin/systemctl and /usr/bin/journalctl. Pass the Cargo unit-test
# executable under /r as RUST_RELEASE_TEST_BIN and run /work/synthetic.sh.
# Never install these stand-ins on the host.
set -eu
umask 077
test -f /.dockerenv
test /work/synthetic.sh -ef /usr/bin/systemctl
test /work/synthetic.sh -ef /usr/bin/journalctl

if [ "$0" != /work/synthetic.sh ]; then
    case "$PWD" in /r/journal-*) ;; *) exit 1 ;; esac
    test "$HOME" = "$PWD" && test "$TMPDIR" = "$PWD"
    test "$TEMP" = "$PWD" && test "$TMP" = "$PWD" && test "$XDG_CACHE_HOME" = "$PWD"
    test "$PATH" = /usr/bin:/bin && test "$LANG" = C
    test -z "$(printenv LD_LIBRARY_PATH || :)" && test -z "$(printenv PROBE_PRIVATE || :)"
    uid=$(id -u)
    scenario=$(cat scenario)
    case "$0" in
        /usr/bin/systemctl)
            test "$*" = "--user --no-pager show codex-rc-rust.service --property=ActiveState,MainPID"
            test "$XDG_RUNTIME_DIR" = "/run/user/$uid"
            test "$DBUS_SESSION_BUS_ADDRESS" = "unix:path=/run/user/$uid/bus"
            echo service >> calls
            cat service
            ;;
        /usr/bin/journalctl)
            test "$#" = 10
            test "$1 $2 $3 $4" = "--quiet --no-pager --boot --since=@$(cat start)"
            case "$5" in --until=@[0-9]*) ;; *) exit 1 ;; esac
            test "$6 $7" = "--lines=501 --output=json"
            test "$8" = "--output-fields=MESSAGE,PRIORITY,_PID,_UID,_SYSTEMD_USER_UNIT"
            test "$9" = "_UID=$uid"
            shift 9
            test "$1" = "_SYSTEMD_USER_UNIT=codex-rc-rust.service"
            echo journal >> calls
            case "$scenario" in
                timeout) printf 'partial'; exec sleep 12 ;;
                error) echo 'private stderr' >&2 ;;
                failure) exit 7 ;;
                excess) exec head -c 8388609 /dev/zero ;;
                event) printf 'partial' >> state/publish-events.log ;;
                transaction) rm publish-transaction.json ;;
                service) echo MainPID=0 > service ;;
                executable) mv codex-rc replaced ;;
                directory) mv state/central state/old; mkdir state/central ;;
            esac
            cat rows
            ;;
        *) exit 1 ;;
    esac
    exit 0
fi

exec /opt/python/bin/python -IB - <<'PY'
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

BASE = Path(os.environ["TMPDIR"]).resolve(strict=True)
BINARY = Path(os.environ["RUST_RELEASE_TEST_BIN"]).resolve(strict=True)
DRIVER = "updates::journal::tests::installed_probe"
SHA = "a" * 40
CLEAN = {"result": "clean", "lines": 3, "diagnostics": {}}


class ManagedProbe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (
            os.getuid() == os.geteuid() != 0
            and BASE == Path("/r")
            and BINARY.is_relative_to(BASE)
            and os.statvfs("/").f_flag & os.ST_RDONLY
            and os.listdir("/sys/class/net") == ["lo"]
        ):
            raise RuntimeError("Use the private network-none builder")

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="journal-", dir=BASE)
        self.addCleanup(folder.cleanup)
        self.root = root = Path(folder.name)
        (root / "config").mkdir()
        (root / "state/central").mkdir(parents=True)
        self.exe = root / "codex-rc"
        shutil.copyfile(BINARY, self.exe)
        self.exe.chmod(0o700)
        self.env = dict.fromkeys(("HOME", "TMPDIR", "TEMP", "TMP", "XDG_CACHE_HOME"), str(root))
        self.env["PROBE_PRIVATE"] = "private"
        self.args = [self.exe, "--exact", DRIVER, "--ignored", "--nocapture"]
        # Keep a separate process of the same executable alive on its private
        # stdin. It has no server, socket, credentials or external state.
        self.live = subprocess.Popen(
            self.args, cwd=root, env=self.env, stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(self.stop_service)
        self.start = int(time.time()) - 5
        self.log = root / "state/publish-events.log"
        self.tx = root / "publish-transaction.json"
        self.calls = root / "calls"
        self.service = root / "service"
        self.service.write_text(f"ActiveState=active\nMainPID={self.live.pid}\n")
        (root / "start").write_text(str(self.start))
        self.tx.write_text(json.dumps({"phase": "switching", "to": SHA, "schema": 25}))
        self.log.write_bytes(b"old" * 2048 + b"\n" + self.event())
        self.rows = [
            self.record(0, self.live.pid + 1, "Application shutdown complete."),
            self.record(1, self.live.pid, "HTTPS certificate SHA-256: " + "e" * 64),
            self.record(2, self.live.pid, "Codex RC is available at https://127.0.0.1:6202/login"),
        ]

    def stop_service(self):
        self.live.kill()
        self.live.wait(timeout=5)
        self.live.stdin.close()

    def event(self, result="started", **fields):
        row = dict(commit=SHA, kind="artifact", time=self.start, caller="private", result=result)
        return (json.dumps(row | fields) + "\n").encode()

    def record(self, cursor, pid, text):
        return {
            "__CURSOR": f"private-{cursor}", "__REALTIME_TIMESTAMP": str(self.start * 1000000),
            "_SYSTEMD_USER_UNIT": "codex-rc-rust.service", "_UID": str(os.getuid()),
            "_PID": str(pid), "PRIORITY": "6", "MESSAGE": text,
        }

    def check(self, expected, *, scenario="ok", rows=None, cwd=None):
        self.calls.write_text("")
        (self.root / "scenario").write_text(scenario)
        data = self.rows if rows is None else rows
        (self.root / "rows").write_bytes(b"".join((json.dumps(row) + "\n").encode() for row in data))
        if isinstance(expected, str):
            expected = {"result": "unverified", "stage": expected}
        result = subprocess.run(
            self.args, cwd=cwd or self.root, env=self.env, input=json.dumps(expected).encode(),
            capture_output=True, timeout=9,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"fixture matched", result.stdout)
        for secret in (b"private", b"127.0.0.1", b"e" * 64, SHA.encode(), os.fsencode(self.root)):
            self.assertNotIn(secret, result.stdout + result.stderr)
        return self.calls.read_text().splitlines()

    def test_switching_and_completed(self):
        self.assertEqual(self.check(CLEAN), ["service", "journal", "service"])
        self.tx.unlink()
        self.log.write_bytes(self.event() + self.event("published", time=self.start + 1))
        rows = self.rows + [self.record(3, self.live.pid, "Workspace read failed status=429 limit=owner private")]
        self.check({"result": "diagnostics", "lines": 4, "diagnostics": {"workspace_limit_owner": 1}},
                   rows=rows + rows[-1:])
        self.check("overflow", rows=self.rows + self.rows[-1:] * 498)

    def test_unrelated_and_unsafe_evidence_does_not_start_commands(self):
        self.assertEqual(self.check(None, cwd=self.root / "config"), [])
        self.tx.write_text(json.dumps({"phase": "prepared", "to": SHA}))
        self.assertEqual(self.check("publication"), [])
        self.tx.write_text(json.dumps({"phase": "switching", "to": "b" * 40}))
        self.assertEqual(self.check("publication"), [])
        self.tx.unlink()
        for changes in (
            {"result": "failed"}, {"time": True}, {"time": self.start - 1},
            {"caller": "other"}, {"commit": "b" * 40}, {"kind": "migration"},
            {"time": self.start + 100},
        ):
            self.log.write_bytes(self.event() + self.event(**({"result": "published"} | changes)))
            self.assertEqual(self.check("publication"), [])
        for data in (
            self.event(), self.event() + self.event("published")[:-1],
            self.event(time=self.start - 1000) + self.event("published"),
            self.event(time=self.start - 1000) + self.event("published", time=self.start - 900),
        ):
            self.log.write_bytes(data)
            self.assertEqual(self.check("publication"), [])
        self.log.write_bytes(self.event() + self.event("published"))
        self.log.chmod(0o644)
        self.assertEqual(self.check("publication"), [])
        self.log.chmod(0o600)
        alias = self.root / "alias"
        os.link(self.log, alias)
        self.assertEqual(self.check("publication"), [])
        self.log.unlink()
        self.log.symlink_to(alias)
        self.assertEqual(self.check("publication"), [])
        self.log.unlink()
        os.mkfifo(self.log)
        self.assertEqual(self.check("publication"), [])

    def test_service_identity(self):
        for output in (
            f"ActiveState=failed\nMainPID={self.live.pid}\n",
            f"MainPID={self.live.pid}\nMainPID={self.live.pid}\nActiveState=active\n",
            f"ActiveState=active\nMainPID={os.getpid()}\n",
            "ActiveState=active\nMainPID=0\n",
        ):
            self.service.write_text(output)
            self.assertEqual(self.check("runtime"), ["service"])

    def test_query_errors(self):
        self.check("journal", rows=[])
        for scenario in ("error", "failure", "excess", "timeout"):
            with self.subTest(scenario=scenario):
                self.check("journal", scenario=scenario)

    def test_recheck_publication_and_installation(self):
        self.check("publication", scenario="event")
        self.log.write_bytes(self.event())
        self.check("publication", scenario="transaction")
        self.log.write_bytes(self.event() + self.event("published"))
        self.check("runtime", scenario="directory")
        self.check("runtime", scenario="service")
        self.service.write_text(f"MainPID={self.live.pid}\nActiveState=active\n")
        self.check("runtime", scenario="executable")


unittest.main(verbosity=2)
PY
