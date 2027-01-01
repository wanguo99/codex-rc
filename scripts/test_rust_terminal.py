"""P5-01. Device-bound WSS with an independent, synthetic SSH PTY."""

import asyncio
from functools import partial
import json
import secrets
import shlex
import ssl
import re
from types import SimpleNamespace
from uuid import uuid4

from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from rust_diff import check, start_python, start_rust
from codex_rc.server.ssh_connector import ApprovedSSHBinding
from codex_rc.server.terminal_mux import namespace
from codex_rc.server.vault import read_vault_key
from rust_fixture import ACTIVE, ENROLL, PIN_SETTING, SAVED, SOCKET, eventually, login, success
from test_rust_accounts import rotate
from test_rust_transport_start import Transport
from test_rust_workspace_frames import main

PROTOCOL = "codex-rc-terminal-v1"
DATA = b"fixture\x03"


class Terminal(Transport):
    def __init__(self, root):
        super().__init__(root, "rpc")
        self.ptys = []
        self.spaces = []
        self.closed = asyncio.Event()

    async def command(self, process):
        if (
            not process.get_terminal_type()
            and process.command
            and process.command.startswith("exec /bin/sh -c ")
        ):
            command = shlex.split(process.command)
            check(len(command) == 4, "fixed shell probe")
            script = command[-1]
            if "list-sessions -F" in script:
                m = re.search(r'tmux -L "(rc-[0-9a-f]{40})-\$slot" list-sessions', script)
                check(bool(m), "bounded namespace")
                self.spaces.append(m[1])
                process.stdout.write(b"2:rc2-" + b"a" * 32 + b"\n")
            elif "list-panes -s -t =rc2-" + "a" * 32 in script:
                process.stdout.write(b"0:56:sh\n")
            else:
                process.exit(1)
                return
            process.exit(0)
            return
        if not process.get_terminal_type():
            return await super().command(process)
        self.ptys.append((process.command, process.get_terminal_type(), process.get_terminal_size()[:2]))
        try:
            if process.command is not None:
                process.exit(1)
                return
            data = await process.stdin.readexactly(len(DATA))
            if data == DATA:
                process.stdout.write(DATA)
            await process.wait_closed()
        finally:
            self.closed.set()


def terminal(client, cert, *, protocols=None, origin=None, cookie=True):
    url = client.headers["Origin"]
    cookies = "; ".join(f"{k}={v}" for k, v in client.cookies.items())
    return connect(
        url.replace("https://", "wss://") + "/api/v2/terminal",
        origin=origin or url,
        ssl=ssl.create_default_context(cafile=str(cert)),
        additional_headers={"Cookie": cookies} if cookie else {},
        subprotocols=protocols or [PROTOCOL, "device." + client.headers["X-RC-Device"]],
        proxy=None,
        open_timeout=5,
        close_timeout=3,
    )


async def denied(client, cert, **opts):
    try:
        async with terminal(client, cert, **opts):
            raise AssertionError("unexpected terminal upgrade")
    except InvalidStatus as exc:
        check(exc.response.status_code == 403, ("upgrade rejected", exc.response.status_code))


async def run(root, binary, dist, port, *, enabled):
    host = Terminal(root)
    url = f"https://127.0.0.1:{port}"
    async with host.serve():
        if binary:
            cfg = root / "test.toml"
            cfg.write_text(
                f"port={port}\nconfig_dir='state'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n"
                + ("ssh_terminal_enabled=true\n" if enabled else "")
            )
            cfg.chmod(0o600)
            service = start_rust(root, port, binary)
        else:
            service = start_python(root, port, dist, ssh_terminal_enabled=enabled)
        with service as (initial, cert, _):
            async with login(url, cert.parent, initial) as client:
                await denied(client, cert)
                password = secrets.token_urlsafe(24)
                view = await rotate(client, initial, password)
                check(success(await client.get("deployment"))["sshTerminal"] is enabled, "deployment")
                if not enabled:
                    await denied(client, cert)
                    check(not host.auth and not host.ptys, "disabled")
                    return
                async with login(url, cert.parent, password) as peer:
                    device = "device." + client.headers["X-RC-Device"]
                    other = "device." + peer.headers["X-RC-Device"]
                    check(device != other, "distinct devices")
                    await denied(client, cert, cookie=False)
                    await denied(client, cert, origin="https://other.invalid")
                    for protocols in (
                        [PROTOCOL],
                        ["codex-rc-v2", device],
                        [PROTOCOL, other],
                        [device, PROTOCOL],
                        [PROTOCOL, device, "extra"],
                    ):
                        await denied(client, cert, protocols=protocols)
                    check(not host.auth, "handshake opened SSH")
                    link = success(await client.post(ENROLL, json=host.enrollment(True)))
                    check(link["state"] == "online" and len(host.auth) == 1, "enrollment")
                    body = dict(
                        type="open",
                        targetId=link["targetId"],
                        epoch=link["connectionEpoch"],
                        threadId=SAVED,
                        pageId=str(uuid4()),
                        cols=80,
                        rows=24,
                        defaultDirectory=True,
                    )
                    for bad, code in ((dict(command="invalid"), "frame"), (dict(epoch="old"), "changed")):
                        async with terminal(client, cert) as ws:
                            await ws.send(json.dumps(body | bad))
                            error = json.loads(await asyncio.wait_for(ws.recv(), 6))
                            check(error == dict(type="error", code=code), ("rejected initial frame", error))
                    check(len(host.auth) == 1 and not host.ptys, "premature SSH")
                    async with terminal(client, cert) as ws:
                        check(ws.subprotocol == PROTOCOL and len(host.auth) == 1, "handshake only")
                        await ws.send(json.dumps(body))
                        ready = json.loads(await asyncio.wait_for(ws.recv(), 10))
                        check(
                            ready
                            == dict(
                                type="ready",
                                user=host.login,
                                windows=False,
                                host="127.0.0.1",
                                port=host.port,
                                cwd=None,
                            ),
                            ("default directory", ready.get("code")),
                        )
                        check(host.ptys == [(None, "xterm-256color", (80, 24))], "PTY shape")
                        check(len(host.auth) == len(host.channels) == 2, "separate authentication")
                        await ws.send(DATA)
                        check(await asyncio.wait_for(ws.recv(), 4) == DATA, "binary echo")
                        await ws.send(json.dumps(dict(type="close")))
                        await asyncio.wait_for(ws.wait_closed(), 5)
                    await asyncio.wait_for(host.closed.wait(), 4)
                    inspect = {key: body[key] for key in ("targetId", "threadId", "epoch", "pageId")} | {
                        "type": "inspect"
                    }
                    async with terminal(client, cert) as ws:
                        await ws.send(json.dumps(inspect | {"cols": 80}))
                        check(json.loads(await ws.recv())["code"] == "frame", "inspect size")
                    async with terminal(client, cert) as ws:
                        await ws.send(json.dumps(inspect))
                        result = json.loads(await asyncio.wait_for(ws.recv(), 9))
                        check(result["type"] == "inventory", ("inventory", result.get("code")))
                        (slot,) = result["slots"]
                        check(
                            slot["slot"] == 2
                            and slot["instance"] == "a" * 32
                            and slot["state"] == "idle"
                            and slot["confirmedAt"] > 0,
                            "slot",
                        )
                        check(
                            len(host.ptys) == 1 and len(host.auth) == 3, "inspect separate SSH without shell"
                        )
                    status = success(await peer.get(f"targets/{link['targetId']}/status"))
                    check(
                        status["connectionEpoch"] == body["epoch"] and status["state"] == "online", "primary"
                    )
                    check(host.paths == [SOCKET] and not host.commands and not host.unexpected, "transport")
                    check(
                        not host.calls("thread/resume") and not host.calls("turn/start"), "history untouched"
                    )
                    owner = SimpleNamespace(user_id=view["user"]["id"], workspace_id=view["workspace"]["id"])
                    binding = ApprovedSSHBinding(
                        "127.0.0.1",
                        host.port,
                        host.login,
                        SOCKET,
                        host.key.export_public_key().decode().strip(),
                    )

                    def expected(data):
                        return namespace(
                            read_vault_key(cert.parent),
                            owner,
                            binding,
                            SimpleNamespace(**data),
                            (host.account, "team"),
                        )

                    async def probe(actor, data):
                        async with terminal(actor, cert) as w:
                            await w.send(json.dumps(data | dict(pageId=str(uuid4()))))
                            result = json.loads(await asyncio.wait_for(w.recv(), 10))
                            check(
                                result["type"] == "inventory" and host.spaces[-1] == expected(data),
                                "native namespace",
                            )

                    check(host.spaces == [expected(inspect)], "reference namespace")
                    base = "targets/" + inspect["targetId"]

                    async def history():
                        page = success(await peer.get(f"{base}/threads/{SAVED}/transcript"))
                        check(page["turns"][0]["items"][0]["text"] == host.private + SAVED, "live history")

                    await history()
                    counts = len(host.paths), len(host.auth)
                    await probe(peer, inspect)
                    await history()
                    check(
                        (len(host.paths), len(host.auth)) == (counts[0], counts[1] + 1),
                        "history transport retained",
                    )
                    await probe(client, inspect | dict(threadId=ACTIVE))
                    x, y, z = host.spaces
                    check(
                        x == y and z != x and len(host.auth) == 5 and len(host.ptys) == 1,
                        "device and thread isolation",
                    )

                    async def relink(account):
                        old = inspect["epoch"]
                        success(await client.post(base + "/disconnect", json=dict(connectionEpoch=old)))
                        async with asyncio.timeout(5):
                            while host.channels:
                                await asyncio.sleep(0.04)
                        host.account = account
                        link = success(
                            await client.post(base + "/connect", json=host.enrollment(True)["credential"])
                        )

                        async def online():
                            v = success(await client.get(base + "/status"))
                            return v["state"] == "online" and v["connectionEpoch"] == link["connectionEpoch"]

                        await eventually(online, 10)
                        inspect["epoch"] = link["connectionEpoch"]
                        check(inspect["epoch"] != old, "fresh epoch")
                        await probe(peer, inspect)
                        return host.spaces[-1]

                    check(await relink(host.account) == x, "stable native identity")
                    check(await relink("second-synthetic") != x, "account isolated")


if __name__ == "__main__":
    main(__doc__, dict(disabled=partial(run, enabled=False), enabled=partial(run, enabled=True)))
