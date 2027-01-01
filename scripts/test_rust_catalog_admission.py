"""F09-049/050. Observe scan admission, sibling isolation and retained attachments over HTTPS."""

import argparse
import asyncio
from pathlib import Path
import secrets
import tempfile

from rust_cli import free_port
from rust_contract import checked, finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, Fixture, login, success
from test_rust_accounts import rotate

ROOTS = {ACTIVE, SAVED}
BAD_ROWS = (
    {"source": {"custom": 7}},
    {"status": {"type": "idle", "activeFlags": [""]}},
    {"status": {"type": "busy"}},
    {"ephemeral": None},
    {"canAcceptDirectInput": 1},
    {"parentThreadId": "  "},
    {"attachedToThreadId": 7},
    {"forkedFromId": ["invalid"]},
    {"model": 7},
    {"modelProvider": {}},
    {"reasoningEffort": False},
    {"cwd": 7},
    {"name": []},
    {"preview": {}},
    {"updatedAt": 2**63},
    {"recencyAt": False},
    {"gitInfo": {"branch": 7}},
)


class Catalog(Fixture):
    def __init__(self, root):
        super().__init__(root)
        self.loaded = ROOTS.copy()
        self.saved = ROOTS.copy()
        self.reset()

    def reset(self):
        self.failure = None
        self.broken_read = None
        self.depth = {}
        self.cursor = None
        self.candidates = [ACTIVE, SAVED]
        self.groups = []

    def page(self, kind, cursor, data):
        depth = self.depth.get(kind, 0)
        if cursor is None:
            n = 0
        elif cursor == self.cursor:
            n = 1
        elif str(cursor).isdecimal():
            n = int(cursor)
        else:
            return {"data": []}
        if n > depth:
            return {"data": []}
        # Keep a real row on each side of the two-page split. For the
        # cursor bound, only the final page carries data.
        split = min(100, len(data) - 1) if depth == 1 and data else 0
        if n == depth:
            if kind in self.depth and self.failure is not None:
                return self.failure
            return {"data": data[split:]}
        return {"data": data[:split], "nextCursor": self.cursor or str(n + 1)}

    async def rpc(self, ws, method, params):
        if method == "initialize" and params["capabilities"] == {"experimentalApi": True}:
            return {"userAgent": "synthetic/1"}
        if method == "thread/loaded/list":
            check(params["limit"] == 100, "loaded page size")
            return self.page("loaded", params.get("cursor"), self.candidates)
        if method == "thread/list" and "includedThreadIds" in params:
            ids = params["includedThreadIds"]
            check(
                params["currentAccountOnly"] and not params["archived"] and 0 < len(ids) <= 100,
                "membership scope",
            )
            if not params.get("cursor"):
                self.groups.append(set(ids))
            return self.page("catalog", params.get("cursor"), [self.meta(i) for i in ids if i in ROOTS])
        if method == "thread/read" and params["threadId"] == ACTIVE and self.broken_read:
            return {"thread": self.meta(ACTIVE) | self.broken_read}
        return await super().rpc(ws, method, params)

    def resumes(self):
        return sorted(p["threadId"] for p in self.calls("thread/resume"))


async def active(owner, host, ids, complete):
    reply = success(await owner.get(host.base + "/active-threads"))
    check(
        reply["epoch"] == host.epoch
        and set(reply["loadedIds"]) == ids
        and {t["id"] for t in reply["threads"]} == ids
        and reply["loadedComplete"] is complete,
        ("unexpected verified snapshot", len(reply["loadedIds"]), reply["loadedComplete"]),
    )


async def scan(owner, host, *, partial=False):
    result = success(await owner.post(host.base + "/scan"))
    check(
        result["epoch"] == host.epoch
        and result["added"] == result["removed"] == 0
        and result["total"] == 2 - int(partial)
        and result["unreadable"] == int(partial),
        ("scan counters", result["added"], result["removed"], result["unreadable"], result["total"]),
    )
    await active(owner, host, {SAVED} if partial else ROOTS, not partial)
    check(host.resumes() == sorted(ROOTS), "attachment replay after incomplete scan")


async def invalid(owner, host, kind, reply):
    host.depth = {kind: 1}
    host.failure = reply
    before = len(host.calls("thread/read"))
    response = await owner.post(host.base + "/scan")
    check(
        response.status_code == 503 and response.json()["code"] == "TARGET_READ_UNAVAILABLE",
        ("invalid page", kind, response.status_code, response.json().get("code")),
    )
    check(len(host.calls("thread/read")) == before, "individual read before all membership pages validated")
    await active(owner, host, set(), False)
    host.reset()
    await scan(owner, host)


async def rows(owner, host):
    # A rejected read is local to one thread. A rejected catalog row
    # invalidates the whole page, even if the row is not a root.
    for broken in ({"id": SAVED}, *BAD_ROWS):
        host.broken_read = broken
        await scan(owner, host, partial=True)
        host.reset()
        await scan(owner, host)
    for broken in BAD_ROWS:
        await invalid(owner, host, "catalog", {"data": [host.meta(ACTIVE) | broken]})
    print("PASS metadata and exact read identity, isolated peer and no automatic replay", flush=True)


async def pages(owner, host):
    host.depth = {"loaded": 1, "catalog": 1}
    host.candidates.extend(f"other-{i}" for i in range(99))
    await scan(owner, host)
    check(
        sorted(map(len, host.groups)) == [1, 100] and set.union(*host.groups) == set(host.candidates),
        "membership batches or independent cursor sets",
    )
    host.reset()
    for kind in ("catalog", "loaded"):
        for broken in (
            {},
            {"data": None},
            {"data": [None]},
            {"data": [], "nextCursor": "1"},
            {"data": [], "nextCursor": "  "},
            {"data": [], "nextCursor": "x" * 4097},
        ):
            await invalid(owner, host, kind, broken)
    await invalid(owner, host, "loaded", {"data": [" " + ACTIVE]})
    await invalid(owner, host, "catalog", {"data": [host.meta("outside")]})
    print("PASS loaded/catalog malformed middle pages and out-of-set IDs never evict attachments", flush=True)


async def boundaries(owner, host):
    for kind in ("loaded", "catalog"):
        host.depth = {kind: 1}
        host.cursor = "页" * 4096
        await scan(owner, host)
        host.reset()
        host.depth = {kind: 1024}
        await scan(owner, host)
        host.reset()
        host.depth = {kind: 1025}
        result = await owner.post(host.base + "/scan")
        check(result.status_code == 503, ("too many cursors", kind, result.status_code))
        await active(owner, host, set(), False)
        host.reset()
        await scan(owner, host)
    print("PASS 4096 Unicode characters, 1024 cursors accepted and 1025 rejected for each source", flush=True)


async def run(root, binary, dist, cases):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Catalog(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (password, cert, _):
            async with login(url, cert.parent, password) as owner:
                await rotate(owner, password, secrets.token_urlsafe(24))
                result = success(await owner.post(ENROLL, json=host.enrollment(False)))
                host.base = "targets/" + result["targetId"]
                host.epoch = result["connectionEpoch"]

                success(await owner.post(host.base + "/scan"))
                await active(owner, host, ROOTS, True)
                for case in cases:
                    host.reset()
                    await case(owner, host)
                check(
                    len(host.auth) == 1
                    and not host.responses
                    and not host.unexpected
                    and not host.calls("turn/start"),
                    "side effect during scan",
                )


if __name__ == "__main__":
    cases = {"rows": rows, "pages": pages, "boundaries": boundaries}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    parser.add_argument("--case", choices=cases)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--python-only", action="store_true")
    modes.add_argument("--candidate-only", action="store_true")
    args = parser.parse_args()
    if not args.python_only and not args.binary:
        parser.error("Rust binary required unless --python-only")
    binaries = [] if args.candidate_only else [None]
    if not args.python_only:
        binaries.append(args.binary.resolve(strict=True))
    for binary in binaries:
        checked.clear()
        print("Rust" if binary else "Python", flush=True)
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(
                run(
                    Path(tmp),
                    binary,
                    args.dist.resolve(strict=True),
                    [cases[args.case]] if args.case else cases.values(),
                )
            )
        finish()
        print("operations", sorted(checked), flush=True)
