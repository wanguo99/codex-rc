"""FE1 isolated two-target browser probe, after runtime_pair.py.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/runtime_pair_targets.py
Use --narrow or PLAYWRIGHT_BROWSER for alternate views. --rust-binary PATH must
serve the same frontend/dist. No external endpoint, account or target options.
"""

import argparse
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import tempfile
from unittest.mock import patch

from codex_rc.passwords import hash_password
from codex_rc.server.config import ServerConfig
from codex_rc.server.trusted_hosts import load_trusted_hosts
from codex_rc.server.vault import initialize_vault_key
from codex_rc.server.web import create_app
from fixture_tls import certificate
from obs03_page import serve
from runtime_pair import DIST, verify_dist
from rust_cli import auth_check, free_port, start
from rust_fixture import ACTIVE, ENROLL, PIN_SETTING, SAVED, TURN, Fixture, eventually, login, success

HERE = Path(__file__).resolve().parent
LABELS = ("alpha", "beta")


class Target(Fixture):
    """Two pinned loopback SSH servers. Same synthetic native IDs, distinct text."""

    def __init__(self, root, label):
        super().__init__(root)
        self.account = label
        self.title = label
        self.loaded = {ACTIVE}
        self.saved = {ACTIVE, SAVED}
        self.pending = None
        self.text = label + " paired message"
        if self.uid == os.geteuid():
            raise RuntimeError("The disposable SSH identity must be distinct from the service")

    def meta(self, thread):
        name = self.title + (" current" if thread == ACTIVE else " history")
        return {**super().meta(thread), "name": name}

    async def rpc(self, ws, method, params):
        # Python uses a separate read-only history connection without approval support.
        if method == "initialize" and "requiredHumanApproval" not in params["capabilities"]:
            return {"userAgent": "synthetic/1"}
        if method == "account/rateLimits/read":
            return {"rateLimits": {"limitId": "synthetic", "primary": {"usedPercent": 12}}}
        result = await super().rpc(ws, method, params)
        if method == "thread/items/list":
            result["data"][0]["item"]["text"] = self.text
        return result

    async def append(self, text):
        self.text += text
        await self.emit("item/agentMessage/delta", turnId=TURN, itemId="answer", delta=text)


@asynccontextmanager
async def server(home, pin, binary):
    if binary:
        port = free_port()
        profile = home / "fixture.toml"
        profile.write_text(
            f"port={port}\nconfig_dir='private'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n"
        )
        profile.chmod(0o600)
        root = home / "private"
        async with AsyncExitStack() as stack:
            with patch.dict(os.environ, {"HOME": str(home), "PATH": os.environ["PATH"]}, clear=True):
                initial = stack.enter_context(start(binary, profile))
            if not initial:
                raise RuntimeError("Expected a fresh Rust profile")
            password = await asyncio.to_thread(auth_check, f"https://127.0.0.1:{port}", root, initial)
            yield port, root, password
        return

    cert, key = certificate(home)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        config = ServerConfig(
            home / "private.sqlite3",
            os.urandom(32),
            frozenset({f"https://127.0.0.1:{port}"}),
            cert,
            key,
            DIST,
            port=port,
            ssh_hosts=load_trusted_hosts(pin),
            ssh_direct_only=True,
        )
        app = create_app(config)
        initialize_vault_key(app.state.connections.registry, home)
        password = secrets.token_urlsafe(24)
        app.state.repository.bootstrap_admin("admin", hash_password(password))
        async with serve(app, listener, cert, key):
            yield port, home, password


class Scenario:
    def __init__(self, client, hosts):
        self.client = client
        self.hosts = hosts
        self.checks = []
        self.targets = {}

    def check(self, name, ok, scope):
        if not ok:
            raise AssertionError(name)
        line = sys._getframe(1).f_lineno
        self.checks.append(
            {
                "id": name,
                "scope": scope,
                "check": f"scripts/frontend_acceptance/runtime_pair_targets.py:{line}",
            }
        )

    async def enroll(self):
        for host in self.hosts:
            body = {**host.enrollment(), "label": host.account}
            result = success(await self.client.post(ENROLL, json=body))
            assert result["state"] == "online" and result["connectionEpoch"]
            self.targets[host.account] = {"target": result["targetId"], "epoch": result["connectionEpoch"]}
        self.alpha, self.beta = self.hosts
        self.path = "targets/" + self.targets["alpha"]["target"]
        self.old = self.targets["alpha"]["epoch"]
        self.revision = await self.saved()
        self.check(
            "FE1-SRV-SSH",
            len(set(t["target"] for t in self.targets.values())) == 2
            and all(h.auth and h.paths and set(h.paths) == {h.expected_path} for h in self.hosts),
            "两个回环合成 SSH 端点实际认证，经固定 StreamLocal 通道接入不同目标",
        )

    async def saved(self):
        return success(await self.client.get(self.path + "/credentials"))["savedPassword"]["revision"]

    async def perform(self, step):
        if step == "delta":
            await self.beta.append(" side")
            await self.alpha.append(" first")
        elif step == "gap":
            await self.alpha.append(" gap")
        elif step == "offline":
            result = success(
                await self.client.post(self.path + "/disconnect", json={"connectionEpoch": self.old})
            )
            self.check("FE1-SRV-offline", result["manuallyDisconnected"], "旧代次明确断开且服务标记手动断开")
        elif step == "rotate":
            self.alpha.password = secrets.token_urlsafe(30)
            self.alpha.title = "renewed"
            self.alpha.text = "renewed paired message"
            result = success(
                await self.client.post(self.path + "/connect", json=self.alpha.enrollment()["credential"])
            )

            async def online():
                status = success(await self.client.get(self.path + "/status"))
                return status if status["state"] == "online" else None

            if result["state"] != "online":
                result = await eventually(online, 10)
            epoch = result["connectionEpoch"]
            revision = await self.saved()
            self.check(
                "FE1-SRV-rotate",
                result["state"] == "online"
                and bool(epoch)
                and epoch != self.old
                and revision != self.revision
                and len(self.alpha.auth) == 2,
                "在同一测试目标显式更换 SSH 密码并重新验证，连接代次和已保存密码修订均轮换",
            )
            stale = await self.client.post(self.path + "/disconnect", json={"connectionEpoch": self.old})
            obsolete = await self.client.delete(
                self.path + "/saved-password", params={"revision": self.revision}
            )
            status = success(await self.client.get(self.path + "/status"))
            self.check(
                "FE1-SRV-stale",
                stale.status_code == 409
                and obsolete.status_code == 409
                and status["state"] == "online"
                and status["connectionEpoch"] == epoch
                and await self.saved() == revision,
                "旧代次断开及旧修订删除密码均被拒绝，已核验的新代次和修订仍有效",
            )
            return {"epoch": epoch}
        elif step == "revoke":
            removed = success(await self.client.delete(self.path))
            denied = await self.client.get(self.path + "/threads")
            visible = success(await self.client.get("targets"))["items"]
            self.check(
                "FE1-SRV-revoke",
                removed["accepted"]
                and denied.status_code in (403, 404)
                and "threads" not in denied.json()
                and [t["id"] for t in visible] == [self.targets["beta"]["target"]],
                "撤去临时目标授权后真实目录拒读，仅保留另一目标",
            )
        elif step == "survivor":
            await self.beta.append(" last")
        elif step == "pending":
            await self.beta.emit("thread/status/changed", status={"type": "active", "activeFlags": []})
        return {}

    def validate(self):
        forbidden = {"thread/start", "thread/delete", "thread/archive", "thread/settings/update"}
        self.check(
            "FE1-SRV-effects",
            all(
                not h.responses
                and not h.unexpected
                and all(p.get("threadId") == ACTIVE for p in h.calls("thread/resume"))
                and all(
                    f.get("method") not in forbidden and not f.get("method", "").startswith("turn/")
                    for f in h.frames
                )
                and all(command == "/usr/bin/id -u" for command in h.commands)
                for h in self.hosts
            ),
            "仅已加载会话允许自动附加，未恢复合成历史、提交审批、执行轮次或删除会话",
        )


async def browser(scenario, mode, port, password, narrow):
    child = await asyncio.create_subprocess_exec(
        "node",
        HERE / "runtime_pair_targets.mjs",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )

    async def send(data):
        child.stdin.write((json.dumps(data) + "\n").encode())
        await child.stdin.drain()

    try:
        await send(
            dict(
                mode=mode,
                port=port,
                password=password,
                narrow=narrow,
                targets=scenario.targets,
                thread=ACTIVE,
            )
        )
        steps = ["delta", "gap", "offline", "rotate", "revoke", "survivor", "pending"]
        while True:
            raw = await asyncio.wait_for(child.stdout.readline(), 50)
            if not raw:
                raise RuntimeError("Browser stopped before reporting its checks")
            item = json.loads(raw)
            if "step" not in item:
                status = await asyncio.wait_for(child.wait(), 10)
                if status or steps:
                    item.setdefault("failed", "FE1-incomplete")
                return item
            step = item["step"]
            if not steps or step != steps.pop(0):
                raise AssertionError("Unexpected fixture command")
            await send(await scenario.perform(step))
    finally:
        if child.returncode is None:
            child.kill()
            await child.wait()


async def run(home, binary, narrow):
    async with AsyncExitStack() as stack:
        hosts = [await stack.enter_async_context(Target(home / label, label).listen()) for label in LABELS]
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        origin = f"https://127.0.0.1:{port}"
        metadata = await verify_dist(origin, root / "tls.crt")
        if binary:
            with binary.open("rb") as stream:
                metadata["binarySha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        client = await stack.enter_async_context(login(origin, root, password))
        scenario = Scenario(client, hosts)
        await scenario.enroll()
        mode = "rust" if binary else "python"
        result = await browser(scenario, mode, port, password, narrow)
        scenario.validate()
        result["serviceChecks"] = scenario.checks
        print(json.dumps(dict(result, backend=mode, **metadata), ensure_ascii=False), flush=True)
        if result.get("failed") or not result.get("checks"):
            raise AssertionError("FE1 target pair failed")


async def wait_for_active_catalog(stack, client, url, root, bindings):
    """For Python cases requiring an already verified ACTIVE row on the first read."""
    from rust_fixture import workbench

    # Discovery requires a device-bound workbench. Only an actual snapshot can
    # certify readiness; an event merely wakes the next read. Do not POST /scan.
    stream = await stack.enter_async_context(workbench(client, url, root, client.headers["X-RC-Device"]))
    async with asyncio.timeout(10):
        for binding in bindings:
            target = binding["target"]
            while True:
                page = success(await client.get(f"targets/{target}/active-threads"))
                assert page["targetId"] == target and page["epoch"] == binding["epoch"]
                if page["loadedComplete"]:
                    assert page["loadedIds"] == [ACTIVE]
                    break
                await stream.recv()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__ or not sys.platform.startswith("linux"):
        parser.error("Use Linux with Python assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe1-targets-") as tmp:
        asyncio.run(run(Path(tmp), binary, args.narrow))
