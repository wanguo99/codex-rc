"""P3-02. Real SFTP directory selection and blank-account catalog evidence."""

import argparse
import asyncio
from pathlib import Path
import secrets
import sqlite3
from contextlib import closing
import tempfile
from unittest.mock import patch
from uuid import uuid4

import asyncssh

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_admission import Host, Target


class Catalog(Host):
    def __init__(self, root):
        super().__init__(root)
        self.blank = {}
        self.invalid = False
        self.long = False
        self.cycle = []
        self.positions = []

    def meta(self, thread):
        row = super().meta(thread)
        if thread in self.blank:
            row.update(cwd=self.blank[thread], ephemeral=self.invalid)
        return row

    async def rpc(self, ws, method, params):
        if method == "thread/start":
            ident = str(uuid4())
            self.blank[ident] = params["cwd"]
            self.loaded.add(ident)
            return {"thread": self.meta(ident)}
        if method == "thread/list" and params.get("cwd"):
            return {"data": []}
        if method == "thread/list" and params.get("sortKey") == "recency_at":
            check(params["currentAccountOnly"] and params["useStateDbOnly"], "catalog scope")
            if self.cycle:
                current, paths, after = self.cycle.pop(0)
                check(params.get("cursor") == current and params["limit"] == 100, "directory position")
                self.positions.append(current)
                return {
                    "data": [dict(self.meta(str(uuid4())), cwd=path) for path in paths],
                    "nextCursor": after,
                }
            cursor = "c" * (4096 if self.long else 32)
            if params.get("cursor"):
                check(params["cursor"] == cursor, "cursor changed")
                return {"data": [dict(self.meta(i), cwd="/other") for i in self.threads[1:3]]}
            return {"data": [self.meta(self.threads[0])], "nextCursor": cursor}
        return await super().rpc(ws, method, params)


async def directory_cycle(t, peer, rust, size):
    """INT-024. A stall refuses the page. A longer cycle keeps the paths and repeated successor."""
    host, common = t.host, t.base + "/directories"
    a, b = "a" * size, "b" * size
    first = (None, ["/workspace/example", "/workspace", "/workspace/example"], a)
    host.positions.clear()
    host.cycle = [
        first,
        (a, ["/rejected"], a),
        (a, ["/workspace", "/workspace/next"], b),
        (b, ["/workspace/final"], a),
        first,
        (a, ["/last"], None),
    ]

    async def page(cursor, paths):
        reply = await t.client.get(common, params={"cursor": cursor} if cursor else {})
        value = success(reply)
        check(value["targetId"] == t.id and value["epoch"] == t.epoch, "wrong directory scope")
        check(value["paths"] == paths, "directory page contents")
        return value["nextCursor"]

    initial = await page(None, ["/workspace", "/workspace/example"])
    check(initial and len(initial) <= 4200, "directory first successor")
    if rust:
        check(a not in initial, "exposed native position")
        check((await peer.get(common, params={"cursor": initial})).status_code == 409, "foreign cursor")
    stall = await t.client.get(common, params={"cursor": initial})
    check(stall.status_code == 503, ("directory stall", stall.status_code))
    check(not {"paths", "nextCursor"} & stall.json().keys(), "stall must reject the whole page")
    later = await page(initial, ["/workspace", "/workspace/next"])
    check(later and later != initial, "directory page did not advance")
    check(await page(later, ["/workspace/final"]) == initial, "directory A -> B -> A")
    fresh = await page(None, ["/workspace", "/workspace/example"])
    if rust:
        check(fresh != initial, "refresh must start an independent traversal")
    check(fresh and await page(fresh, ["/last"]) is None, "normal end after refresh")
    check(not host.cycle and host.positions == [None, a, a, b, None, a], "unexpected directory reads")
    check(not host.calls("thread/start") and not host.calls("turn/start"), "paging created a thread")


async def exercise(t, peer, rust):
    host, owner = t.host, t.client
    tree = t.base + "/directory-tree"
    common = t.base + "/directories"
    scope = {"connectionEpoch": t.epoch}
    parent = host.file_root / "workspace"
    await directory_cycle(t, peer, rust, 32)
    if rust:
        await directory_cycle(t, peer, rust, 4096)
    empty = parent / "empty"
    empty.mkdir()
    (parent / "regular").write_bytes(b"file")
    (parent / "link").symlink_to("empty")
    for name in (".codex", ".SSH", ".git", "private\ue000", "format\u00ad"):
        (parent / name).mkdir()

    async def browse(**kw):
        return await owner.post(tree, json=scope | kw)

    def token(page, name):
        return next(item["token"] for item in page["items"] if item["name"] == name)

    root = success(await browse())
    choice = token(root, "workspace")
    view = success(await browse(directory=choice))
    check([i["name"] for i in view["items"]] == ["empty", "example"], "unsafe children")
    page = success(await browse(directory=token(view, "empty")))
    check(not page["items"] and page["selectionToken"], "empty folder")
    for invalid in (dict(directory=""), dict(directory="d" * 4201), dict(cursor="c" * 129)):
        check((await browse(**invalid)).status_code == 422, "field length")
    for index in range(85):
        (parent / f"page-{index:02}").mkdir()
    page1 = success(await browse(directory=choice))
    cursor = page1["nextCursor"]
    check(len(page1["items"]) == 80 and 0 < len(cursor) <= 128, "tree cursor")
    page2 = success(await browse(directory=choice, cursor=cursor))
    check(len({i["name"] for i in page1["items"] + page2["items"]}) == 87, "tree paging")
    (parent / "changed").mkdir()
    check((await browse(directory=choice, cursor=cursor)).status_code == 409, "mixed directory pages")

    original = asyncssh.SFTPServer.scandir

    async def listing(server, path):
        if path == b"/workspace/empty":
            raise asyncssh.SFTPPermissionDenied("synthetic permission change")
        async for row in original(server, path):
            yield row

    async def too_many(server, path):
        if path == b"/workspace":
            for i in range(8193):
                yield asyncssh.SFTPName(
                    filename=f"row-{i}".encode(), attrs=asyncssh.SFTPAttrs(permissions=0o40700)
                )
        else:
            async for row in original(server, path):
                yield row

    with patch.object(asyncssh.SFTPServer, "scandir", too_many):
        over = await browse(directory=choice)
        check(over.status_code == 409, ("too many entries", over.status_code))
    cwd = page["cwd"]
    auth = dict(cwd=cwd, directoryToken=page["selectionToken"])
    with patch.object(asyncssh.SFTPServer, "scandir", listing):
        denied = success(await t.create(t.body(**auth)))
        check(denied["state"] == "rejected", "READDIR permission not rechecked")
    for data in (dict(auth, cwd="/workspace"), dict(auth, directoryToken=choice)):
        check(success(await t.create(t.body(**data)))["state"] == "rejected", "changed path or purpose")
    other = Target(peer, host, None, {"targetId": t.id, "connectionEpoch": t.epoch})
    check(success(await other.create(other.body(**auth)))["state"] == "rejected", "device mismatch")

    async def mkdir(client=owner, **kw):
        return await client.post(common, json=scope | dict(parent=token(view, "empty"), name="新 项目") | kw)

    for fields in (
        {"parent": root["breadcrumbs"][0]["token"]},
        {"parent": "/workspace"},
        {"parent": page["selectionToken"]},
        {"connectionEpoch": "old"},
    ):
        response = await mkdir(**fields)
        check(response.status_code == 409, ("mkdir scope", response.status_code))
    check((await mkdir(peer)).status_code == 409, "foreign device")
    for name in ("..", "/x", "a\\b", ".SSH", ".ßh", ".ſſh", ".coDeX-Rc", "\u00ad", "界" * 86, " "):
        response = await mkdir(name=name)
        check(response.status_code == (422 if rust else 409), ("unsafe name", name, response.status_code))
    with patch.object(asyncssh.SFTPServer, "scandir", listing):
        check((await mkdir()).status_code == 409, "mkdir without READDIR")
    check(not list(empty.iterdir()), "unapproved child")
    response = await mkdir()
    child = success(response)
    check(
        response.status_code == 201
        and child["cwd"] == "/workspace/empty/新 项目"
        and child["selectionToken"],
        "created child selection",
    )
    check((empty / "新 项目").stat().st_mode & 0o777 == 0o700, "mkdir mode")
    check((await mkdir()).status_code == 409 and len(list(empty.iterdir())) == 1, "duplicate child")
    check(not host.calls("fs/getMetadata") and not host.calls("thread/start"), "unverified path probed")
    original_mkdir = asyncssh.SFTPServer.mkdir

    def lost(server, path, attrs):
        original_mkdir(server, path, attrs)
        raise asyncssh.SFTPFailure("lost response")

    def forbidden(*args):
        raise asyncssh.SFTPPermissionDenied("read only")

    for fake, message in [(lost, "未能确认"), (forbidden, "无权")]:
        with patch.object(asyncssh.SFTPServer, "mkdir", fake):
            failed = await mkdir(name=fake.__name__)
        check(
            failed.status_code == 409
            and message in failed.json()["detail"]
            and not failed.json().get("phase"),
            ("mkdir failure", failed.status_code, failed.json().get("code")),
        )
    token(success(await browse(directory=token(view, "empty"))), "lost")
    check(not (empty / "forbidden").exists(), "denied creation")
    result = success(await t.create(t.body(**auth)))
    check(result["state"] == "confirmed" and result["threadId"] in host.blank, "signed blank thread")
    check(not host.calls("turn/start"), "blank creation sent input")
    host.long = rust
    paths = success(await owner.get(common))
    check(paths["paths"] == ["/workspace", cwd], ("first page omitted blank", paths["paths"]))
    cursor = paths["nextCursor"]
    check(0 < len(cursor) <= 4200, "long directory position")
    next_page = success(await owner.get(common, params=dict(cursor=cursor)))
    check(next_page["paths"] == ["/other"] and not next_page["nextCursor"], "later page")
    host.invalid = True
    check(success(await t.create(t.body(cwd=cwd)))["state"] == "rejected", "ephemeral reused")
    host.invalid = False
    check(success(await t.create(t.body(cwd=cwd)))["state"] == "confirmed", "fresh blank not reusable")
    check(len(host.calls("thread/start")) == 2 and not host.calls("turn/start"), "unexpected input")
    host.loaded.clear()
    await t.switch("other-synthetic-account")
    check((await owner.get(common, params=dict(cursor=cursor))).status_code == 409, "stale cursor")
    check(success(await t.create(t.body(cwd=cwd)))["state"] == "rejected", "new epoch used old blank")
    check(len(host.calls("fs/getMetadata")) == 2 and not host.unexpected, "unexpected native call")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Catalog(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, db):
            async with login(url, cert.parent, initial) as client:
                secret = secrets.token_urlsafe(24)
                await rotate(client, initial, secret)
                async with login(url, cert.parent, secret) as peer:
                    link = success(await client.post(ENROLL, json=host.enrollment(False)))
                    await exercise(Target(client, host, None, link), peer, binary is not None)
                    with closing(sqlite3.connect(db)) as connection:
                        rows = connection.execute(
                            "SELECT device_id,object_id,outcome FROM audit WHERE action='directory.create'"
                        ).fetchall()
                        check(
                            rows == [(client.headers["X-RC-Device"], link["targetId"], "success")],
                            "wrong or duplicate directory audit",
                        )
    print("PASS", "Rust" if binary else "Python", "directory permissions, scope, paging and blank reuse")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None] + ([args.binary.resolve(strict=True)] if args.binary else []):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
