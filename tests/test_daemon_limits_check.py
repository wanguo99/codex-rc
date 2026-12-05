"""Check the stand-alone probe against an isolated App Server, without a real daemon."""

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from websockets.asyncio.server import unix_serve

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/codex-daemon-limits-check.cjs"
PROXY = """#!/usr/bin/env python3
import os
import socket
import sys
import threading

assert sys.argv[1:] == ['app-server', 'proxy']
conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
conn.connect(os.environ['CODEX_RC_FIXTURE_SOCKET'])

def feed():
    while data := os.read(0, 65536):
        conn.sendall(data)
    conn.shutdown(socket.SHUT_WR)

threading.Thread(target=feed, daemon=True).start()
while data := conn.recv(65536):
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
"""


class DaemonLimitsCheck(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if not cls.node or os.name != "posix":
            raise unittest.SkipTest("The local socket fixture requires Node.js and POSIX")
        result = subprocess.run(
            [cls.node, "-p", "typeof WebSocket"], capture_output=True, text=True, check=True, timeout=5
        )
        if result.stdout.strip() != "function":
            raise unittest.SkipTest("The probe requires the Node.js WebSocket client")

    async def run_probe(self, reply, account_type):
        calls = []
        account = {
            "account": {"type": account_type, "email": "private@example.invalid"} if account_type else None,
            "requiresOpenaiAuth": True,
            "userId": "private-fixture-user",
        }

        async def exchange(ws):
            async for raw in ws:
                request = json.loads(raw)
                method = request["method"]
                calls.append(method)
                if method == "initialized":
                    continue
                if method == "initialize":
                    response = {"result": {}}
                elif method == "account/read":
                    self.assertEqual(request["params"], {"refreshToken": False})
                    response = {"result": account}
                elif method == "account/rateLimits/read":
                    self.assertEqual(request["params"], {})
                    if isinstance(reply, str):
                        await ws.send(reply)
                        continue
                    response = reply
                else:
                    self.fail(f"Unexpected method: {method}")
                await ws.send(json.dumps({"jsonrpc": "2.0", "id": request["id"], **response}))

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            proxy = root / "codex"
            proxy.write_text(PROXY)
            proxy.chmod(0o700)
            control = root / "control.sock"
            async with unix_serve(exchange, control):
                proc = await asyncio.create_subprocess_exec(
                    self.node,
                    str(SCRIPT),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env={
                        **os.environ,
                        "PATH": str(root) + os.pathsep + os.environ.get("PATH", os.defpath),
                        "CODEX_RC_FIXTURE_SOCKET": str(control),
                    },
                )
                try:
                    stdout, stderr = await asyncio.wait_for(proc.communicate(), 5)
                finally:
                    if proc.returncode is None:
                        proc.kill()
                        await proc.wait()

        self.assertEqual(calls, ["initialize", "initialized", "account/read", "account/rateLimits/read"])
        self.assertEqual(stderr, b"")
        self.assertNotIn(b"private", stdout)
        return proc.returncode, json.loads(stdout)

    async def test_only_reports_quota_windows_and_classifies_failures(self):
        cases = (
            ("account-auth-required", {"error": {"code": -32600, "message": "authentication required"}}),
            (
                "upstream-auth",
                {"error": {"code": -32603, "message": "failed to fetch: HTTP 401 private@example.invalid"}},
            ),
            ("no-snapshots", {"error": {"code": -32603, "message": "no snapshots returned"}}),
            ("upstream-fetch-failed", {"error": {"code": -32603, "message": "failed to fetch: timeout"}}),
            ("no-windows", {"result": {"rateLimits": {"limitId": "codex"}}}),
            (
                "ok",
                {"result": {"rateLimitsByLimitId": {"other": {}, "codex": {"primary": {"usedPercent": 61}}}}},
            ),
        )
        for outcome, reply in cases:
            with self.subTest(outcome=outcome):
                account = None if outcome == "account-auth-required" else "chatgpt"
                code, result = await self.run_probe(reply, account)
                self.assertEqual(code, 0)
                self.assertEqual(result["account"], account or "none")
                self.assertEqual(result["limits"], outcome)
                self.assertEqual(result["windows"], int(outcome == "ok"))

    async def test_malformed_upstream_reply_does_not_log_raw_data(self):
        code, result = await self.run_probe("private-fixture-payload", "chatgpt")
        self.assertEqual(code, 1)
        self.assertEqual(result, {"diagnostic": "invalid-response", "stage": "limits"})
