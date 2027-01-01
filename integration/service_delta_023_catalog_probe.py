"""Private process. Reuse the pinned target setup and supply identical six-page catalogs."""

import asyncio
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import test_rust_models as upstream
from rust_diff import check, private_environment


def item(index):
    return f"fixture-{index}"


class Catalog(upstream.Models):
    async def rpc(self, ws, method, p):
        if method != "model/list":
            return await super().rpc(ws, method, p)
        check(p["limit"] == 100 and p["includeHidden"] is False, "catalog request")
        page = int(p.get("cursor", 0))
        check(0 <= page <= 5, "unbounded catalog")
        if page == 5:
            return dict(data=[dict(model="tail")])
        rows = [dict(model=item(i) if i < self.visible else " ") for i in range(page * 100, (page + 1) * 100)]
        return dict(data=rows, nextCursor=str(page + 1))


async def observe(t, peer, outsider, key, binary):
    h = t.host
    check(not h.calls("model/list"), "unexpected warm cache")
    h.saved.remove(h.threads[-1])
    for route, path, query, provider in (
        ("H065", t.base + "/models", dict(epoch=t.epoch), None),
        ("H097", t.thread(-1) + "/models", dict(archived=True), "local"),
    ):
        start = len(h.calls("model/list"))
        response = await t.client.get(path, params=query)
        data = response.json()
        calls = h.calls("model/list")[start:]
        check(
            calls
            and all(
                row.get("modelProvider") == provider and row.get("cursor") == (str(i) if i else None)
                for i, row in enumerate(calls)
            ),
            "cursor progression or provider",
        )
        rows = data.get("items", [])
        ids = [row["model"] for row in rows]
        record = dict(
            service="Rust" if binary else "Python",
            route=route,
            visible=h.visible,
            status=response.status_code,
            calls=len(calls),
            items=len(ids),
            tail="tail" in ids,
            exact=data.get("provider") == provider
            and data.get("available") is True
            and ids == [item(i) for i in range(h.visible)] + ["tail"]
            and all(row["model"] == row["displayName"] for row in rows),
            paginationConflict=data.get("code") == "HTTP_409" and "模型目录分页异常" in str(data),
        )
        print(json.dumps(record, sort_keys=True), flush=True)
    check(
        not h.unexpected
        and not h.loaded
        and not any(
            h.calls(method)
            for method in (
                "thread/read",
                "thread/resume",
                "thread/start",
                "thread/settings/update",
                "turn/start",
            )
        ),
        "implicit activity",
    )


if __name__ == "__main__":
    check(sys.argv[1:] == ["D"], "D only")
    with (
        patch.object(upstream, "Models", Catalog),
        patch.object(upstream, "exercise", observe),
        patch.object(upstream, "print", lambda *args: None, create=True),
    ):
        for visible in (0, 499, 500):
            Catalog.visible = visible
            for program in (None, Path("/rc/D")):
                with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                    asyncio.run(upstream.run(Path(tmp), program, Path("/lab/frontend/dist")))
    upstream.finish()
