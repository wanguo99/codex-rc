"""F08-004/019/026. Verify scoped catalog admission before native discovery."""

import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
from time import monotonic

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_connection_capacity import authorize, connect
from test_rust_shared_reads import Host, blocked


PROBE = dict(
    archived=False,
    currentAccountOnly=True,
    useStateDbOnly=True,
    cursor=None,
    limit=1,
    sortKey="updated_at",
    sortDirection="desc",
    sourceKinds=["cli", "vscode", "exec", "appServer", "unknown"],
    modelProviders=[],
)

REFUSALS = {
    "error": "未接受会话目录",
    "bad-row": "未接受会话目录",
    "bad-cursor": "未接受会话目录",
    "lost": "验证期间断开",
    "timeout": "读取会话目录超时",
    "init-timeout": "初始化超时",
}


class Catalog(Host):
    def __init__(self, root, case):
        super().__init__(root)
        self.case = case
        self.first = []
        self.probe = None
        self.began = None
        if case == "custom":
            self.expected_path = "/fixture/approved.sock"
        if case == "discovery":
            self.block = "thread/loaded/list"

    async def handle(self, ws):
        host = self

        class Gate:
            async def __aiter__(gate):
                async for raw in ws:
                    frame = json.loads(raw)
                    method = frame.get("method")
                    if host.probe is None:
                        host.first.append(method)
                        if host.case == "init-timeout" and method == "initialize":
                            host.began = monotonic()
                            continue
                        if method == "thread/list":
                            host.probe = frame["params"]
                            host.began = monotonic()
                            if host.case == "timeout":
                                continue
                            if host.case == "lost":
                                await ws.close()
                                return
                            if host.case == "error":
                                error = {"code": -32600, "message": host.private}
                                await ws.send(json.dumps({"id": frame["id"], "error": error}))
                                continue
                            results = {
                                "bad-row": {"data": [dict(host.meta(ACTIVE), gitInfo={"branch": False})]},
                                "bad-cursor": {"data": [], "nextCursor": "  "},
                                "partial": {"data": [], "nextCursor": "more"},
                                "empty": {"data": []},
                            }
                            if host.case in results:
                                await ws.send(json.dumps({"id": frame["id"], "result": results[host.case]}))
                                continue
                    yield raw

            async def send(gate, data):
                await ws.send(data)

        await super().handle(Gate())

    async def released(self):
        async with asyncio.timeout(5):
            while self.channels or self.clients:
                await asyncio.sleep(0.02)
        check(not self.responses and not self.unexpected, "unexpected upstream operation")
        check(not self.commands or self.commands == ["/usr/bin/id -u"], "unexpected SSH command")
        check(not self.calls("thread/resume") and not self.calls("turn/interrupt"), "native side effect")

    def verify(self):
        if self.case == "init-timeout":
            check(self.first == ["initialize"], "operation before init")
        else:
            check(self.probe == PROBE, "unscoped catalog probe")
            check(self.first == ["initialize", "initialized", "thread/list"], "verification order")
        check(self.paths == [self.expected_path] and len(self.auth) == 1, "wrong SSH scope")


async def compare(client, host, db, owner):
    if host.case == "custom":
        with db:
            base = authorize(db, owner, host)
        epoch = await connect(client, base, host)
        host.verify()
        check(
            success(await client.get(base + "/status"))["binding"]["socketPath"] == host.expected_path, "pin"
        )
        async with blocked(host, "thread/items/list", 1) as read:
            job = read(client, f"{base}/threads/{ACTIVE}/transcript")
            await host.wait(1)
            check(host.paths == [host.expected_path] * 2 and len(host.auth) == 1, "second approved stream")
            host.held.clear()
            success(await client.post(base + "/disconnect", json={"connectionEpoch": epoch}))
            check((await asyncio.wait_for(job, 5)).is_error, "in-flight read survived disconnect")
        await host.released()
        return

    response = await client.post(
        ENROLL, json=host.enrollment(), timeout=4 if host.case == "discovery" else 29
    )
    host.verify()
    if host.case in REFUSALS:
        check(response.status_code == 409 and response.json()["code"] == "HTTP_409", "enrollment rejection")
        check(REFUSALS[host.case] in response.json()["detail"] and host.private not in response.text, "stage")
        if host.case.endswith("timeout"):
            seconds = 20 if host.case == "init-timeout" else 7
            check(seconds - 1 <= monotonic() - host.began < seconds + 2, "stage deadline")
        for table in ("targets", "target_passwords", "approved_bindings"):
            check(
                db.execute(f"SELECT COUNT(*) FROM {table}").fetchone() == (0,),
                "published without verification",
            )
    else:
        entry = success(response)
        expected = {"empty": True, "partial": None, "discovery": False}[host.case]
        check(entry["state"] == "online" and entry["catalogEmpty"] is expected, "catalog evidence")
        if host.case == "discovery":
            # The reference may defer discovery until a workbench subscribes.
            # Even if started eagerly, a withheld list cannot delay enrollment.
            check(len(host.channels) == 1, "disconnected during admission")
            host.held.clear()
        success(
            await client.post(
                f"targets/{entry['targetId']}/disconnect", json={"connectionEpoch": entry["connectionEpoch"]}
            )
        )
    await host.released()


async def run(root, binary, dist, case):
    port = free_port()
    async with Catalog(root, case).listen() as host:
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service as (initial, cert, path), closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as client:
                owner = await rotate(client, initial, secrets.token_urlsafe(24))
                await compare(client, host, db, owner)
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print("PASS", "Rust" if binary else "Python", case, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    cases = ("custom", "discovery", "empty", "partial", *REFUSALS)
    parser.add_argument("--case", choices=cases, action="append")
    args = parser.parse_args()
    for binary in [None, args.binary.resolve(strict=True)] if args.binary else [None]:
        for case in args.case or cases:
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True), case))
    finish()
