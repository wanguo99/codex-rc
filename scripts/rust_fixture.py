"""Disposable SSH host and synthetic shared App Server for the headless binary."""

import asyncio
import json
import os
import pwd
import secrets
import ssl
import sys
from contextlib import asynccontextmanager, nullcontext
from uuid import uuid4

import asyncssh
import httpx
from websockets.asyncio.server import unix_serve
from websockets.exceptions import ConnectionClosed

ACTIVE = str(uuid4())
SAVED = str(uuid4())
CHILD = str(uuid4())
TURN = "synthetic-turn"
MACOS = sys.platform == "darwin"
PIN_SETTING = "macos_ssh_known_hosts" if MACOS else "ssh_known_hosts"
ENROLL = "enroll-macos-ssh" if MACOS else "enroll-ssh"
LOGIN = "nobody"
SOCKET = "macos-default" if MACOS else f"/home/{LOGIN}/.codex/app-server-control/app-server-control.sock"


def metadata(thread_id, active=True):
    return {
        "id": thread_id,
        "cwd": "/workspace",
        "name": "Live fixture" if thread_id == ACTIVE else "History fixture",
        "source": "cli" if thread_id != CHILD else {"subAgent": "other"},
        "status": {"type": "active", "activeFlags": []} if active else {"type": "idle"},
        "canAcceptDirectInput": True,
        "updatedAt": 100,
    }


def approval():
    return {
        "id": 42,
        "method": "item/commandExecution/requestApproval",
        "params": {
            "threadId": ACTIVE,
            "turnId": TURN,
            "itemId": "shell",
            "command": "pwd",
            "cwd": "/workspace",
        },
    }


def question():
    return {
        "id": "request-question",
        "method": "item/tool/requestUserInput",
        "params": {
            "threadId": ACTIVE,
            "turnId": TURN,
            "itemId": "question",
            "questions": [
                {
                    "header": "Example",
                    "question": "Which value?",
                    "id": "value",
                    "isOther": False,
                    "isSecret": False,
                    "options": [
                        {"label": "First", "description": "Option 1"},
                        {"label": "Second", "description": "Option 2"},
                    ],
                }
            ],
        },
    }


async def proxy_channel(process, path):
    reader, writer = await asyncio.open_unix_connection(path)

    async def relay(src, dst):
        while data := await src.read(65536):
            dst.write(data)
            await dst.drain()
        dst.write_eof()

    try:
        await asyncio.gather(relay(process.stdin, writer), relay(reader, process.stdout))
    except (OSError, asyncssh.Error):
        pass
    finally:
        writer.close()
        await writer.wait_closed()
        process.exit(0)


class Fixture:
    def __init__(self, root):
        self.root = root
        self.cwd = "/workspace"
        self.file_root = root / "sftp"
        (self.file_root / "workspace" / "example").mkdir(parents=True)
        self.path = root / "test.sock"
        self.password = secrets.token_urlsafe(30)
        self.key = asyncssh.generate_private_key("ssh-ed25519")
        self.client = asyncssh.generate_private_key("ssh-ed25519")
        self.auth = []
        self.paths = []
        self.login = LOGIN
        self.expected_path = SOCKET
        self.uid = pwd.getpwnam(LOGIN).pw_uid
        self.commands = []
        self.frames = []
        self.clients = set()
        self.channels = set()
        self.responses = []
        self.loaded = {ACTIVE, CHILD}
        self.saved = {SAVED, ACTIVE, CHILD}
        self.running = True
        self.account = "synthetic"
        self.pending = approval()
        self.unexpected = []

    def calls(self, method):
        return [f.get("params", {}) for f in self.frames if f.get("method") == method]

    async def broadcast(self, frame):
        for ws in list(self.clients):
            await ws.send(json.dumps(frame))

    async def emit(self, method, **params):
        await self.broadcast({"method": method, "params": {"threadId": ACTIVE, **params}})

    async def resolve(self):
        request = self.pending
        self.pending = None
        await self.emit("serverRequest/resolved", requestId=request["id"])

    def meta(self, thread):
        data = metadata(thread, thread == ACTIVE and self.running)
        data["cwd"] = self.cwd
        if thread not in self.loaded:
            data["status"] = {"type": "notLoaded"}
        return data

    async def handle(self, ws):
        self.clients.add(ws)
        try:
            async for raw in ws:
                frame = json.loads(raw)
                self.frames.append(frame)
                method = frame.get("method")
                if not method:
                    self.responses.append(frame)
                    if self.pending and frame["id"] == self.pending["id"]:
                        await self.resolve()
                    continue
                if "id" not in frame:
                    continue
                result = await self.rpc(ws, method, frame.get("params", {}))
                await ws.send(json.dumps({"id": frame["id"], "result": result}))
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(ws)

    async def rpc(self, ws, method, params):
        if method == "initialize":
            assert params["capabilities"]["requiredHumanApproval"] is True
            return {"userAgent": "synthetic/1"}
        if method == "account/read":
            assert params["refreshToken"] is False
            return {
                "account": {"type": "chatgpt"},
                "userId": self.account,
                "workspaceRouting": {"chatgptAccountId": "team"},
            }
        if method == "thread/loaded/list":
            return {"data": sorted(self.loaded)}
        if method == "thread/list":
            assert params["currentAccountOnly"] and params["archived"] is False
            requested = params.get("includedThreadIds", sorted(self.saved))
            return {"data": [self.meta(i) for i in requested if i in self.saved][: params["limit"]]}
        if method == "thread/read":
            return {"thread": self.meta(params["threadId"])}
        if method == "thread/resume":
            thread = params["threadId"]
            assert thread in self.saved
            assert set(params) == {"threadId", "excludeTurns", "initialTurnsPage"}
            self.loaded.add(thread)
            if thread == ACTIVE and self.pending:
                await ws.send(json.dumps(self.pending))
            return {
                "thread": self.meta(thread),
                "initialTurnsPage": await self.rpc(ws, "thread/turns/list", params),
            }
        if method == "thread/turns/list":
            status = "inProgress" if self.running else "completed"
            return {
                "data": [{"id": TURN, "status": status, "itemsView": "notLoaded", "items": []}]
                if params["threadId"] == ACTIVE
                else []
            }
        if method == "thread/items/list":
            return {
                "data": [
                    {
                        "turnId": TURN,
                        "item": {"id": "answer", "type": "agentMessage", "text": "Fixture reply"},
                    }
                ]
            }
        if method == "turn/steer":
            return {"turnId": params["expectedTurnId"]}
        if method == "turn/start":
            return {"turn": {"id": "new-turn", "status": "inProgress", "items": []}}
        if method == "fs/getMetadata":
            return {"isDirectory": True, "isFile": False, "isSymlink": False}
        if method == "thread/start":
            tid = str(uuid4())
            self.saved.add(tid)
            self.loaded.add(tid)
            return {"thread": dict(self.meta(tid), cwd=params["cwd"])}
        self.unexpected.append(method)
        return {}

    def write_pin(self, valid=True):
        pin = self.root / "known_hosts"
        key = self.key if valid else asyncssh.generate_private_key("ssh-ed25519")
        pin.write_bytes(f"[127.0.0.1]:{self.port} ".encode() + key.export_public_key())
        pin.chmod(0o600)

    @asynccontextmanager
    async def listen(self, native=False, *, port=0):
        host = self

        class Host(asyncssh.SSHServer):
            def connection_made(self, conn):
                self.conn = conn
                host.channels.add(conn)

            def connection_lost(self, exc):
                host.channels.discard(self.conn)

            def begin_auth(self, username):
                return True

            def password_auth_supported(self):
                return True

            def public_key_auth_supported(self):
                return True

            def validate_password(self, username, password):
                host.auth.append((username, "password"))
                return username == host.login and password == host.password

            def validate_public_key(self, username, key):
                host.auth.append((username, "key"))
                return username == host.login and key == host.client.convert_to_public()

            def unix_connection_requested(self, dest_path):
                host.paths.append(dest_path)
                if MACOS or dest_path != host.expected_path:
                    return False
                return self.conn.forward_unix_connection(str(host.path))

        async def channel(process):
            host.commands.append(process.command)
            if process.command == "/usr/bin/id -u":
                process.stdout.write(f"{host.uid}\n".encode())
                process.exit(0)
            elif MACOS and process.command and process.command.endswith("exec codex app-server proxy'"):
                host.paths.append("macos-default")
                await proxy_channel(process, host.path)
            else:
                process.exit(1)

        async with nullcontext() if native else unix_serve(self.handle, path=str(self.path)):
            async with await asyncssh.create_server(
                Host,
                "127.0.0.1",
                port,
                server_host_keys=[self.key],
                process_factory=channel,
                config=None,
                encoding=None,
                sftp_factory=lambda ch: asyncssh.SFTPServer(ch, chroot=os.fsencode(self.file_root)),
            ) as server:
                self.port = server.get_port()
                self.write_pin()
                try:
                    yield self
                finally:
                    for ch in list(self.channels):
                        ch.close()

    def enrollment(self, remember=True):
        return {
            "label": "Loopback fixture",
            "address": "127.0.0.1",
            "port": self.port,
            "macosUser" if MACOS else "linuxUser": self.login,
            "credential": {
                "operationId": str(uuid4()),
                "method": "password",
                "password": self.password,
                "remember": remember,
            },
        }


class PairedFixture(Fixture):
    primary = None
    history = None

    async def rpc(self, ws, method, params):
        if method == "initialize":
            if self.primary is None:
                self.primary = ws
                assert params["capabilities"] == {"experimentalApi": True, "requiredHumanApproval": True}
            else:
                assert params["capabilities"] == {"experimentalApi": True}
                self.history = ws
                return {"userAgent": "synthetic/history"}
        if ws is not self.primary:
            assert method in {"account/read", "thread/turns/list", "thread/items/list", "thread/read"}
        return await super().rpc(ws, method, params)


async def create_operator(url, root, admin_password, username, role):
    """Create a separate RC account and complete its first password change."""
    temporary = secrets.token_urlsafe(24)
    password = secrets.token_urlsafe(24)
    async with login(url, root, admin_password) as creator:
        success(
            await creator.post(
                "admin/users",
                json={"username": username, "password": temporary, "platformRole": role},
            )
        )
    async with login(url, root, temporary, username) as account:
        success(
            await account.post("auth/password", json={"currentPassword": temporary, "newPassword": password})
        )
    return password


@asynccontextmanager
async def login(url, root, password, user="admin"):
    from rust_contract import async_response

    tls = ssl.create_default_context(cafile=str(root / "tls.crt"))
    async with httpx.AsyncClient(
        base_url=f"{url}/api/v2/",
        verify=tls,
        trust_env=False,
        timeout=20,
        event_hooks={"response": [async_response]},
    ) as c:
        version = (await c.get("auth/session")).json()["loginVersion"]
        c.headers.update({"Origin": url, "X-RC-Login": version})
        r = await c.post("auth/login", json={"username": user, "password": password})
        assert r.status_code == 200, (r.status_code, r.json().get("code"))
        c.headers["X-RC-Device"] = (await c.get("auth/session")).json()["deviceId"]
        yield c


def success(response):
    if response.is_error:
        raise AssertionError((response.request.url.path, response.status_code, response.json().get("code")))
    return response.json()


async def connection_check(host, url, root, password):
    async with login(url, root, password) as c:
        assert not success(await c.get("targets"))["items"]
        host.write_pin(False)
        r = await c.post(ENROLL, json=host.enrollment())
        assert r.status_code == 403 and not host.auth, (r.status_code, r.json().get("code"))
        host.write_pin()
        value = success(await c.post(ENROLL, json=host.enrollment()))
        assert value["state"] == "online" and host.paths == [SOCKET]
        assert host.commands[0] == "/usr/bin/id -u"
        path = f"targets/{value['targetId']}"
        assert success(await c.get(path + "/credentials"))["savedPassword"]
        active = success(await c.get(path + "/active-threads"))
        assert active["loadedIds"] == [ACTIVE]
        assert active["threads"][0]["activeTurnId"] == TURN
        assert {t["id"] for t in success(await c.get(path + "/threads"))["threads"]} == {ACTIVE, SAVED}
        assert [p["threadId"] for p in host.calls("thread/resume")] == [ACTIVE]
        assert not host.responses
        req = success(await c.get(path + f"/threads/{ACTIVE}/interactions"))["pending"]
        assert len(req) == 1 and req[0]["command"] == "pwd"
        assert success(await c.get(path + "/pending"))["items"][0]["pendingCount"] == 1
        history = success(await c.get(path + f"/threads/{ACTIVE}/transcript"))
        assert history["turns"][0]["items"][0]["text"] == "Fixture reply"
        await host.resolve()
        await asyncio.sleep(0.05)
        assert success(await c.get(path + "/pending"))["items"] == []
        assert not host.unexpected, host.unexpected
        print(
            "PASS: Ed25519 pin before authentication, loopback UID, scoped discovery, approval replay and remote resolution"
        )
        return path, value["connectionEpoch"]


async def eventually(check, seconds=5):
    async with asyncio.timeout(seconds):
        while True:
            value = await check()
            if value:
                return value
            await asyncio.sleep(0.04)


def workbench(c, url, root, device):
    import websockets

    return websockets.connect(
        url.replace("https://", "wss://") + "/api/v2/events",
        origin=url,
        ssl=ssl.create_default_context(cafile=str(root / "tls.crt")),
        additional_headers={"Cookie": "; ".join(f"{name}={v}" for name, v in c.cookies.items())},
        subprotocols=["codex-rc-v2", "device." + device],
        proxy=None,
    )


async def session_check(host, url, root, password, path, epoch, stubs):
    from rust_stubs import exercise_stubs

    async with login(url, root, password) as c:
        base = path + "/threads"
        live = base + "/" + ACTIVE
        target = path.split("/")[1]
        await exercise_stubs(c, stubs, host, target, ACTIVE, epoch)

        def op(**fields):
            return {"operationId": str(uuid4()), "connectionEpoch": epoch, **fields}

        import websockets

        def stream(device):
            return workbench(c, url, root, device)

        try:
            async with stream(str(uuid4())):
                raise AssertionError("A different device unexpectedly connected")
        except websockets.exceptions.InvalidStatus as error:
            assert error.response.status_code == 403
        async with stream(c.headers["X-RC-Device"]) as ws:

            async def event(kind):
                async with asyncio.timeout(4):
                    async for raw in ws:
                        frame = json.loads(raw)
                        if frame["type"] == kind:
                            return frame
                raise AssertionError("workbench stream closed early")

            versions = await event("targets.changed")
            assert versions["targets"][target]["epoch"] == epoch
            await ws.send(json.dumps({"type": "workbench.ping", "sequence": 1}))
            assert (await event("workbench.pong"))["sequence"] == 1
            await ws.send(
                json.dumps(
                    {
                        "type": "transcript.subscribe",
                        "subscription": 1,
                        "scope": {"target": target, "epoch": epoch, "threadId": ACTIVE},
                    }
                )
            )
            snapshot = await event("transcript.live")
            assert snapshot["reset"] and snapshot["turns"][0]["items"][0]["text"] == "Fixture reply"
            await host.emit("item/agentMessage/delta", turnId=TURN, itemId="answer", delta=" appended")
            change = await event("transcript.live")
            assert not change["reset"] and change["turns"][0]["items"][0]["delta"] == " appended"
        print("PASS: authenticated WSS, device check, workbench ping, selected transcript and text delta")

        async def pending():
            rows = success(await c.get(live + "/interactions"))["pending"]
            return rows[0] if rows else None

        for request, decision, expected in [
            (approval(), {"choice": "decline"}, {"decision": "decline"}),
            (question(), {"answers": {"value": ["Second"]}}, {"answers": {"value": {"answers": ["Second"]}}}),
        ]:
            host.pending = request
            await host.broadcast(request)
            current = await eventually(pending)
            url_reply = live + "/interactions/" + current["key"] + "/responses"
            payload = op(contextVersion=current["contextVersion"], **decision)
            wrong = dict(payload, contextVersion="0" * 64)
            assert (await c.post(url_reply, json=wrong)).status_code == 409
            result = success(await c.post(url_reply, json=payload))
            assert result["state"] in ("confirmed", "awaiting_confirmation")

            async def resolved():
                return (
                    success(await c.get(path + "/operations/" + payload["operationId"]))["state"]
                    == "confirmed"
                )

            await eventually(resolved)
            assert host.responses[-1] == {"id": request["id"], "result": expected}
            assert not await pending()
            duplicate = success(await c.post(url_reply, json=payload))
            assert duplicate["state"] == "confirmed"
        assert len(host.responses) == 2
        # The daemon may replay the same callback through a different browser
        # or after a reconnect. A fresh RC operation ID cannot grant it twice.
        host.pending = approval()
        await host.broadcast(host.pending)
        replay = await eventually(pending)
        path_reply = live + "/interactions/" + replay["key"] + "/responses"
        assert (
            await c.post(path_reply, json=op(contextVersion=replay["contextVersion"], choice="decline"))
        ).status_code == 409
        await host.resolve()
        assert len(host.responses) == 2
        await asyncio.sleep(0.05)
        version = success(await c.get(live + "/control"))["inputVersion"]
        async with login(url, root, password) as peer:
            foreign = success(await peer.get(live + "/control"))["inputVersion"]
            assert foreign != version
        body = op(text="Fixture continuation", expectedTurnId=TURN, inputVersion=version)
        for changes in (
            {"connectionEpoch": str(uuid4())},
            {"expectedTurnId": "old"},
            {"inputVersion": foreign},
        ):
            assert (await c.post(live + "/messages", json=dict(body, **changes))).status_code == 409
        sent = await asyncio.gather(*[c.post(live + "/messages", json=body) for _ in range(2)])
        assert all(success(r)["state"] == "confirmed" for r in sent)
        assert len(host.calls("turn/steer")) == 1 and host.calls("turn/steer")[0]["expectedTurnId"] == TURN
        assert (await c.post(live + "/messages", json=dict(body, text="Changed"))).status_code == 409
        host.running = False
        await host.emit("turn/completed", turn={"id": TURN, "status": "completed"})

        async def idle():
            return success(await c.get(live + "/control"))["thread"]["status"] == "idle"

        await eventually(idle)
        assert (
            success(await c.post(live + "/messages", json=op(text="Fixture message", expectedTurnId=None)))[
                "state"
            ]
            == "confirmed"
        )
        assert len(host.calls("turn/start")) == 1
        assert success(await c.post(base + "/" + SAVED + "/resume", json=op()))["threadId"] == SAVED
        assert host.calls("thread/resume")[-1]["threadId"] == SAVED
        assert len(host.calls("turn/start")) == 1
        print(
            "PASS: manual approval and answers, stale contexts, deduplication, turn steer/start, explicit history resume"
        )
        common = success(await c.get(path + "/directories"))["paths"]
        assert common == ["/workspace"]
        assert (await c.post(base, json=op(cwd="/unlisted"))).status_code == 403
        assert not host.calls("fs/getMetadata")
        assert success(await c.post(base, json=op(cwd=common[0])))["state"] == "confirmed"
        tree = path + "/directory-tree"

        async def browse(directory=None):
            return success(await c.post(tree, json={"connectionEpoch": epoch, "directory": directory}))

        home = await browse()
        assert home["selectionToken"] is None
        node = next(n["token"] for n in home["items"] if n["name"] == "workspace")
        parent = await browse(node)
        assert parent["cwd"] == "/workspace" and parent["selectionToken"]
        mkdir = {"connectionEpoch": epoch, "parent": node, "name": "created"}
        for bad in ["../bad", "a/b", ".ssh", ".codex"]:
            assert (await c.post(path + "/directories", json=dict(mkdir, name=bad))).status_code == 422
        child = success(await c.post(path + "/directories", json=mkdir))
        assert child["cwd"] == "/workspace/created"
        assert (await c.post(path + "/directories", json=mkdir)).status_code == 409
        payload = op(cwd=child["cwd"], directoryToken=child["selectionToken"])
        assert (await c.post(base, json=dict(payload, cwd="/workspace/example"))).status_code == 409
        async with login(url, root, password) as other:
            assert (await other.post(base, json=payload)).status_code == 409
        created = success(await c.post(base, json=payload))
        assert created["state"] == "confirmed" and created["threadId"]
        assert host.calls("thread/start") == [{"cwd": "/workspace"}, {"cwd": "/workspace/created"}]
        assert len(host.calls("turn/start")) == 1
        selected = host.file_root / "workspace" / "created"
        selected.rename(selected.with_name("moved"))
        selected.symlink_to("moved", target_is_directory=True)
        stale = op(cwd=child["cwd"], directoryToken=child["selectionToken"])
        assert (await c.post(base, json=stale)).status_code == 409
        assert len(host.calls("thread/start")) == 2
        assert not host.unexpected, host.unexpected
        print(
            "PASS: SFTP navigation and mkdir, selected and common directories, rejection of stale, linked, cross-device and arbitrary paths"
        )

        fresh, foreign = str(uuid4()), str(uuid4())
        host.saved.add(fresh)
        host.loaded.update([fresh, foreign])
        for tid in [foreign, fresh]:
            await host.broadcast({"method": "thread/started", "params": {"thread": host.meta(tid)}})

        async def discovered():
            return any(p["threadId"] == fresh for p in host.calls("thread/resume"))

        await eventually(discovered, 2)
        assert not any(p["threadId"] == foreign for p in host.calls("thread/resume"))
        host.loaded.difference_update([foreign, fresh])
        await host.emit("thread/closed", threadId=fresh)
        assert len(host.calls("turn/start")) == 1
        print("PASS: native thread event triggers owner-verified discovery without starting a turn")


@asynccontextmanager
async def fixture_loopback(path, port, process):
    """Route bytes inside the networkless CLI fixture, without parsing RPC."""
    active = set()

    async def pump(source, sink):
        while data := await source.read(65536):
            sink.write(data)
            await sink.drain()

    async def bridge(reader, writer):
        task = asyncio.current_task()
        active.add(task)
        remote = None
        streams = []
        try:
            stream, remote = await asyncio.open_connection("127.0.0.1", port)
            streams = [asyncio.create_task(pump(reader, remote)), asyncio.create_task(pump(stream, writer))]
            await asyncio.wait(streams, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for stream in streams:
                stream.cancel()
            if remote is not None:
                remote.close()
            writer.close()
            await asyncio.gather(*streams, return_exceptions=True)
            active.discard(task)

    async with asyncio.timeout(12), httpx.AsyncClient(trust_env=False) as client:
        while True:
            if process.returncode is not None:
                raise AssertionError("The isolated WebSocket listener exited")
            try:
                if (await client.get(f"http://127.0.0.1:{port}/readyz")).status_code == 200:
                    break
            except httpx.ConnectError:
                pass
            await asyncio.sleep(0.05)
    try:
        async with await asyncio.start_unix_server(bridge, path=path):
            path.chmod(0o600)
            yield
    finally:
        for task in active:
            task.cancel()
        await asyncio.gather(*active, return_exceptions=True)


@asynccontextmanager
async def private_codex(host, *, flags=(), standard_socket=False, loopback=False):
    """Foreground process with no inherited login, proxy, or Codex environment."""
    import shutil

    cli = shutil.which("codex")
    if not cli:
        raise RuntimeError("A Codex CLI is required for --native")
    home = host.root / "home"
    data = home / ".codex"
    data.mkdir(parents=True, mode=0o700, exist_ok=True)
    env = {"HOME": str(home), "CODEX_HOME": str(data), "PATH": os.environ["PATH"], "LANG": "C.UTF-8"}
    runtime = home / "run"
    runtime.mkdir(mode=0o700, exist_ok=True)
    env.update(TMPDIR=str(runtime), XDG_RUNTIME_DIR=str(runtime))
    if standard_socket:
        host.path = data / "app-server-control" / "app-server-control.sock"
        host.path.parent.mkdir(mode=0o700, exist_ok=True)
    listen = f"unix://{host.path}"
    if loopback:
        import socket
        from rust_cli import free_port

        if not standard_socket or {name for _, name in socket.if_nameindex()} != {"lo"}:
            raise RuntimeError("The native listener requires a private loopback namespace")
        port = free_port()
        listen = f"ws://127.0.0.1:{port}"
        print("Isolated native WebSocket listener, local fixture socket and official CLI proxy")
    version = await asyncio.create_subprocess_exec(
        cli,
        "--version",
        cwd=home,
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    print("Testing", (await version.communicate())[0].decode().strip(), "in a disposable profile")
    process = await asyncio.create_subprocess_exec(
        cli,
        "app-server",
        *flags,
        "--listen",
        listen,
        cwd=home,
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        if loopback:
            async with fixture_loopback(host.path, port, process):
                yield cli, home, env
            return
        async with asyncio.timeout(12):
            while not host.path.is_socket():
                if process.returncode is not None:
                    raise AssertionError("The isolated App Server did not open the requested socket")
                await asyncio.sleep(0.05)
        yield cli, home, env
    finally:
        if process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 5)
            except TimeoutError:
                process.kill()
                await process.wait()


async def native_check(host, url, root, password):
    from websockets.asyncio.client import unix_connect

    async with unix_connect(str(host.path), uri="ws://localhost/", proxy=None) as other:

        async def call(method, params):
            key = str(uuid4())
            await other.send(json.dumps({"method": method, "id": key, "params": params}))
            async with asyncio.timeout(10):
                async for frame in other:
                    value = json.loads(frame)
                    if value.get("id") == key:
                        assert "result" in value, (method, value.get("error", {}).get("code"))
                        return value["result"]
            raise AssertionError("App Server ended before reply")

        await call(
            "initialize",
            {"clientInfo": {"name": "fixture", "version": "1"}, "capabilities": {"experimentalApi": True}},
        )
        await other.send(json.dumps({"method": "initialized"}))
        identity = await call("account/read", {"refreshToken": False})
        assert identity.get("account") is None
        async with login(url, root, password) as c:
            expected = host.uid
            host.uid = 0
            refused = await c.post(ENROLL, json=host.enrollment(remember=False))
            assert refused.status_code == 403 and not host.paths
            host.uid = expected
            print("PASS: mismatched loopback UID denied before opening the native channel")
            status = success(await c.post(ENROLL, json=host.enrollment(remember=False)))
            assert status["state"] == "online"
            target = "targets/" + status["targetId"]
            assert success(await c.get(target + "/credentials"))["savedPassword"] is None
            assert success(await c.get(target + "/account"))["type"] is None
            epoch = status["connectionEpoch"]
            # Mirror just this existing private directory in the synthetic SFTP jail.
            cwd = (host.root / "workspace").resolve()
            cwd.mkdir()
            (host.file_root / str(cwd).lstrip("/")).mkdir(parents=True)
            page = success(await c.post(target + "/directory-tree", json={"connectionEpoch": epoch}))
            for part in cwd.parts[1:]:
                token = next(n["token"] for n in page["items"] if n["name"] == part)
                page = success(
                    await c.post(
                        target + "/directory-tree", json={"connectionEpoch": epoch, "directory": token}
                    )
                )
            assert page["cwd"] == str(cwd)
            op = success(
                await c.post(
                    target + "/threads",
                    json={
                        "connectionEpoch": epoch,
                        "operationId": str(uuid4()),
                        "cwd": page["cwd"],
                        "directoryToken": page["selectionToken"],
                    },
                )
            )
            assert op["state"] == "confirmed", op["state"]
            tid = op["threadId"]
            assert tid in (await call("thread/loaded/list", {"limit": 100}))["data"]
            result = await call("thread/read", {"threadId": tid, "includeTurns": False})
            assert result["thread"]["id"] == tid and result["thread"]["cwd"] == str(cwd)
            success(await c.post(target + "/scan", json={}))
            assert tid in success(await c.get(target + "/active-threads"))["loadedIds"]
            details = success(await c.get(target + "/threads/" + tid + "/details"))
            assert details["thread"]["attached"] is True
            history = success(await c.get(target + "/threads/" + tid + "/transcript"))
            assert not history["turns"]
            success(await c.post(target + "/disconnect", json={"connectionEpoch": epoch}))
            assert tid in (await call("thread/loaded/list", {"limit": 100}))["data"]
            print(
                "PASS: isolated official App Server, independent client, SSH/SFTP creation, unchanged original thread after RC disconnect"
            )


async def proxy_check(url, root, password, address, ports, secret, work):
    def form(os_name, login):
        field = "macosUser" if os_name == "macos" else "windowsUser"
        return {
            "address": address,
            "port": ports[os_name]["port"],
            field: login,
            "credential": {
                "method": "password",
                "password": secret,
                "remember": True,
                "operationId": str(uuid4()),
            },
            "label": os_name + "-" + login,
        }

    async def enroll(c, platform, login):
        body = form(platform, login)
        info = success(
            await c.post(
                "ssh-host-check", json={"address": address, "port": body["port"], "linuxUser": login}
            )
        )
        assert info["sshPlatform"] == platform
        result = success(await c.post(f"enroll-{platform}-ssh", json=body))
        assert result["state"] == "online" and result["binding"]["socketPath"] == platform + "-default"
        return result

    async def view(c, target):
        scope = f"targets/{target['targetId']}"
        threads = success(await c.get(scope + "/active-threads"))["loadedIds"]
        assert len(threads) == 1
        thread = scope + "/threads/" + threads[0]
        pending = success(await c.get(thread + "/interactions"))["pending"]
        assert len(pending) == 1
        request = pending[0]
        body = {
            "operationId": str(uuid4()),
            "connectionEpoch": target["connectionEpoch"],
            "contextVersion": request["contextVersion"],
            "choice": "decline",
        }
        return f"{thread}/interactions/{request['key']}/responses", body

    async with login(url, root, password) as owner:
        first = await enroll(owner, "macos", "alpha")
        second = await enroll(owner, "macos", "bravo")
        for platform in ("windows", "macos"):
            unavailable = await owner.post(f"enroll-{platform}-ssh", json=form(platform, "charlie"))
            assert unavailable.status_code == 502, (
                platform,
                unavailable.status_code,
                unavailable.json().get("code"),
            )
        win = await enroll(owner, "windows", "alpha")
        assert len({first["targetId"], second["targetId"], win["targetId"]}) == 3
        assert len(success(await owner.get("targets"))["items"]) == 3
        temporary = secrets.token_urlsafe(24)
        success(await owner.post("admin/users", json={"username": "reader", "password": temporary}))
        async with login(url, root, temporary, "reader") as reader:
            success(
                await reader.post(
                    "auth/password",
                    json={"currentPassword": temporary, "newPassword": secrets.token_urlsafe(30)},
                )
            )
            del reader.headers["X-RC-Device"]
            reader.headers["X-RC-Device"] = success(await reader.get("auth/session"))["deviceId"]
            assert success(await reader.get("targets"))["items"] == []
            assert (await reader.get("admin/account-tickets")).status_code == 403
            assert (await reader.post("admin/users/generated", json={})).status_code == 403
            other = await enroll(reader, "macos", "alpha")
            for client, foreign in ((reader, first), (owner, other)):
                for suffix in ("/active-threads", "/credentials", "/status", "/threads", "/limits"):
                    assert (await client.get(f"targets/{foreign['targetId']}" + suffix)).status_code == 404
                assert (await client.post(f"targets/{foreign['targetId']}/batch", json={})).status_code == 404
            a, b = await asyncio.gather(view(owner, first), view(reader, other))
            r1, r2 = await asyncio.gather(owner.post(a[0], json=a[1]), reader.post(b[0], json=b[1]))
            assert sorted([r1.status_code, r2.status_code]) == [200, 409], (r1.status_code, r2.status_code)
            await asyncio.sleep(0.15)
            for c, target in ((owner, first), (reader, other)):
                assert not success(await c.get(f"targets/{target['targetId']}/pending"))["items"]
            assert success(await owner.get(f"targets/{second['targetId']}/pending"))["items"]
        for target, home, sep in [(first, "/Users/alpha", "/"), (win, "C:\\Users\\alpha", "\\")]:
            scope = "targets/" + target["targetId"]
            epoch = {"connectionEpoch": target["connectionEpoch"]}
            assert success(await owner.get(scope + "/directories"))["paths"] == [home]
            tree = success(await owner.post(scope + "/directory-tree", json=epoch))
            assert tree["cwd"] == home
            token = next(n["token"] for n in tree["items"] if n["name"] == "work")
            request = {**epoch, "parent": token, "name": "测试项目"}
            if target is win:
                for reserved in ["NUL.txt", "con", "COM1", "foo:stream", "name."]:
                    assert (
                        await owner.post(scope + "/directories", json=dict(request, name=reserved))
                    ).status_code == 422
            page = success(await owner.post(scope + "/directories", json=request))
            assert page["cwd"] == sep.join([home, "work", "测试项目"])
            create = {
                **epoch,
                "operationId": str(uuid4()),
                "directoryToken": page["selectionToken"],
                "cwd": page["cwd"],
            }
            receipt = success(await owner.post(scope + "/threads", json=create))
            assert receipt["state"] == "confirmed" and receipt["threadId"]
        print("PASS: signed macOS and Windows SFTP choices, native paths, reserved names and Unicode")
        actions = (work / "actions").read_text().splitlines()
        assert all("unexpected" not in action for action in actions)
        for platform, user in (("macos", "alpha"), ("macos", "bravo"), ("windows", "alpha")):
            assert actions.count(f"{platform} {user} start") == 1
            assert actions.count(f"{platform} {user} probe") == 1
            assert actions.count(f"{platform} {user} proxy") >= 2
        for platform in ("macos", "windows"):
            assert f"{platform} charlie start" not in actions
        assert actions.count("macos alpha auth") == 2
        print(
            "PASS: isolated Windows/macOS command simulations, verified missing-only startup, independent Mac accounts, shared resolution and ownership"
        )


async def recovery_check(host, url, root, password, path):
    import time

    async with login(url, root, password) as client:

        async def status():
            return success(await client.get(path + "/status"))

        before = await status()
        attempts = len(host.auth)
        starts = len(host.calls("turn/start"))
        sent = len(host.calls("turn/steer"))
        now = time.monotonic()
        for ch in list(host.channels):
            ch.abort()

        async def restored():
            value = await status()
            if value["state"] == "online" and value["connectionEpoch"] != before["connectionEpoch"]:
                return value

        await asyncio.sleep(0.25)
        async with login(url, root, password) as peer:
            success(await peer.get(path + "/status"))
            await asyncio.sleep(0.25)
            assert len(host.auth) == attempts, "a second login bypassed the backoff"
        current = await eventually(restored, 10)
        assert time.monotonic() - now >= 2.9
        assert len(host.auth) == attempts + 1
        assert len(host.calls("turn/start")) == starts and len(host.calls("turn/steer")) == sent
        assert (
            await client.post(path + "/disconnect", json={"connectionEpoch": before["connectionEpoch"]})
        ).status_code == 409
        body = {"connectionEpoch": current["connectionEpoch"]}
        assert success(await client.post(path + "/disconnect", json=body))["manuallyDisconnected"]
        failed = await client.post(
            path + "/connect",
            json={"operationId": str(uuid4()), "method": "password", "password": secrets.token_urlsafe(20)},
        )
        assert failed.status_code == 403 and (await status())["manuallyDisconnected"]
        attempts = len(host.auth)
        async with login(url, root, password) as other:
            for route in ("targets", path + "/status", path + "/credentials"):
                success(await other.get(route))
            await asyncio.sleep(0.25)
            assert len(host.auth) == attempts and (await status())["manuallyDisconnected"]
        key = host.client.export_private_key("openssh").decode()
        online = success(
            await client.post(
                path + "/connect",
                json={"operationId": str(uuid4()), "method": "private_key", "privateKey": key},
            )
        )
        assert online["state"] == "online" and not online["manuallyDisconnected"]
        assert host.auth[-1][1] == "key"
        assert (
            await client.post(
                path + "/recovery",
                json={
                    "connectionEpoch": online["connectionEpoch"],
                    "expectedRevision": online["recoveryRevision"],
                    "policy": "enabled",
                },
            )
        ).status_code == 403
        attempts = len(host.auth)
        for ch in list(host.channels):
            ch.abort()

        async def offline():
            return (await status())["state"] != "online"

        await eventually(offline)
        async with workbench(client, url, root, client.headers["X-RC-Device"]):
            await asyncio.sleep(3.3)
        assert len(host.auth) == attempts, "one-time key re-enabled an old password"
        assert not any(
            host.password.encode() in f.read_bytes() or key.encode() in f.read_bytes()
            for f in root.iterdir()
            if f.is_file()
        )
        print(
            "PASS: bounded link recovery, no replay, stale epoch, durable manual disconnect, ephemeral key, encrypted password"
        )
        # A one-time key must never silently reactivate an old password for automatic recovery.
        success(await client.post(path + "/disconnect", json={"connectionEpoch": None}))
        online = success(await client.post(path + "/connect", json=host.enrollment()["credential"]))
        policy = {
            "connectionEpoch": online["connectionEpoch"],
            "expectedRevision": online["recoveryRevision"],
            "policy": "enabled",
        }
        result = success(await client.post(path + "/recovery", json=policy))
        assert result["recoveryPolicy"] == "enabled"
        assert (await client.post(path + "/recovery", json=policy)).status_code == 409
        return online["connectionEpoch"]


async def restart_check(host, url, root, password, path, epoch):
    start = len(host.auth)

    async def ready():
        return len(host.auth) > start

    await eventually(ready, 10)
    async with login(url, root, password) as client:

        async def online():
            value = success(await client.get(path + "/status"))
            if value["state"] == "online":
                return value

        current = await eventually(online)
        assert current["connectionEpoch"] != epoch and current["recoveryPolicy"] == "enabled"
        assert len(host.auth) == start + 1
        info = success(await client.get(path))
        rename = {"label": "Updated SSH", "expectedRevision": info["configRevision"]}
        updated = success(await client.patch(path, json=rename))
        assert updated["configRevision"] == info["configRevision"] + 1
        assert updated["label"] == rename["label"]
        assert (await client.patch(path, json=rename)).status_code == 409
        assert (await online())["connectionEpoch"] == current["connectionEpoch"]

        # Switching accounts with no transport to deliver account/updated
        # must stop recovery before RC reads the new account's directory.
        observed = [len(host.calls(m)) for m in ("thread/list", "thread/resume")]
        host.account = "changed-while-disconnected"
        for ch in list(host.channels):
            ch.abort()

        async def refused():
            status = success(await client.get(path + "/status"))
            return status["state"] == "failed" and status["errorCode"] == "NATIVE_ACCOUNT_CHANGED"

        await eventually(refused, 10)
        assert observed == [len(host.calls(m)) for m in ("thread/list", "thread/resume")]
        attempts = len(host.auth)
        async with workbench(client, url, root, client.headers["X-RC-Device"]):
            await asyncio.sleep(0.35)
        assert len(host.auth) == attempts
        current = success(await client.post(path + "/reconnect", json={"operationId": str(uuid4())}))
        assert current["state"] == "online" and current["recoveryPolicy"] == "disabled"
        print("PASS: label revision retains transport and offline account change blocks automatic attachment")
        host.account = "different-native-identity"
        before = len(host.calls("turn/start"))
        body = {
            "operationId": str(uuid4()),
            "connectionEpoch": current["connectionEpoch"],
            "text": "Never deliver",
            "expectedTurnId": None,
        }
        denied = await client.post(path + "/threads/" + SAVED + "/messages", json=body)
        assert denied.status_code == 409
        await asyncio.sleep(0.15)
        assert len(host.calls("turn/start")) == before
        inactive = success(await client.get(path + "/status"))
        assert inactive["state"] == "failed"
        assert inactive["errorCode"] == "NATIVE_ACCOUNT_CHANGED"
        print("PASS: explicitly enabled recovery on process restart and invalidation on account change")
        saved = success(await client.get(path + "/credentials"))["savedPassword"]
        assert (
            await client.delete(path + "/saved-password", params={"revision": str(uuid4())})
        ).status_code == 409
        success(await client.delete(path + "/saved-password", params={"revision": saved["revision"]}))
        missing = await client.post(path + "/reconnect", json={"operationId": str(uuid4())})
        assert missing.status_code == 409 and missing.json()["code"] == "SAVED_SSH_CREDENTIALS_UNAVAILABLE"
        success(await client.delete(path))
        assert (await client.get(path + "/status")).status_code in (403, 404)
        print("PASS: saved-password version, reconnect without credentials, grant removal")
