"""P5-01. Paired account-scoped preferences and private catalog probes."""

from uuid import uuid4
from rust_diff import check
from rust_fixture import success
from test_rust_capabilities import Catalog, main


class Directory(Catalog):
    def __init__(self, root):
        super().__init__(root)
        self.threads = [str(uuid4()) for _ in range(502)]
        self.saved = set(self.threads[:-1])
        self.lookups = []

    async def rpc(self, ws, method, p):
        if method == "thread/list" and p.get("includedThreadIds") and p.get("limit") == 100:
            check(p["currentAccountOnly"] and p["useStateDbOnly"], "account-only lookups")
            ids = p["includedThreadIds"]
            self.lookups.append((p["archived"], ids))
            return dict(
                data=[
                    dict(self.meta(i), archived=p["archived"])
                    for i in ids
                    if i in self.threads and (i == self.threads[-1]) == p["archived"]
                ]
            )
        return await super().rpc(ws, method, p)


async def verify(t, peer, other):
    c = t.client
    path = t.base + "/preferences"
    h = t.host
    ids = h.threads
    a, b = ids[0], ids[-1]
    initial = success(await c.get(path))
    check(initial["writable"] and initial["revision"] == 0, "fresh")
    check((await other.get(path)).status_code in (403, 404), "other user")

    async def send(rev, data):
        return await c.patch(
            path, json=dict(connectionEpoch=t.epoch, scope=initial["scope"], revision=rev, data=data)
        )

    h.lookups.clear()
    check((await send(0, dict(manualOrder=ids))).status_code == 409 and not h.lookups, "cap before RPC")
    check((await send(0, dict(pins=[str(uuid4())]))).status_code == 409, "foreign id")
    check(initial == success(await peer.get(path)), "atomic rejection")
    h.lookups.clear()
    refs = ids[:101] + [b]
    data = dict(pins=[b, a, b], manualOrder=refs + [b], seen={a: "1" * 24, b: None})
    saved = success(await send(0, data))
    check(saved == success(await peer.get(path)) and saved["revision"] == 1, "shared revision")
    check(saved["data"] == dict(data, pins=[b, a], manualOrder=refs), "deduplicated")
    batches = sorted(refs)
    expected = [(archived, chunk) for chunk in (batches[:100], batches[100:]) for archived in (False, True)]
    check(h.lookups == expected, ("directory probes", [(ar, len(rows)) for ar, rows in h.lookups]))
    h.lookups.clear()
    check((await send(0, dict(pins=[ids[333]]))).status_code == 409, "stale")
    data["seen"][a] = "2" * 24
    changed = success(await send(1, data))
    check(not h.lookups and changed["data"]["seen"][a] == "2" * 24, "seen-only CAS")
    entry = dict(
        targetId=t.id,
        connectionEpoch=t.epoch,
        scope=initial["scope"],
        revision=2,
        positions={ids[1]: 1, ids[2]: 0},
    )
    for malformed in [
        dict(pinned=0, targets=[entry]),
        dict(pinned=False, targets=[]),
        dict(pinned=False, targets=[entry, entry]),
        dict(pinned=True, targets=[entry | dict(positions={})]),
        dict(pinned=True, targets=[entry | dict(revision=True)]),
    ]:
        check((await c.patch("session-order", json=malformed)).status_code == 422, "invalid order")
    check(not h.lookups, "invalid order before directory")
    order = dict(pinned=False, targets=[entry])
    (saved,) = success(await c.patch("session-order", json=order))
    check(saved["revision"] == 3 and saved["manualRanks"] == {ids[2]: 0, ids[1]: 1}, "slots")
    check(saved["data"]["manualOrder"][:3] == [a, ids[2], ids[1]], "hidden slot")
    check((await c.patch("session-order", json=order)).status_code == 409, "stale order")
    check(success(await peer.get(path)) == saved, "order visible")
    check(not h.calls("thread/resume") and not h.calls("turn/start"), "no loading")


if __name__ == "__main__":
    main(Directory, verify)
