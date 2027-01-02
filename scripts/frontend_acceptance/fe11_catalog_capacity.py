"""Exhaust the fixed ASGI catalog fixture in isolation, independently of soak timing.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/fe11_catalog_capacity.py --result .local/capacity.json

Use a new output path. No deployed service, network origin override, real users,
browser, fault injection or changes to the sustained-load script are involved.
"""

import argparse
import asyncio
import hashlib
import json
import os
import tempfile
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

USERS = 5
PER_OWNER = 2
THREADS = tuple(str(UUID(int=i + 1)) for i in range(100))
SIZE = 30
OFFSETS = range(0, len(THREADS), SIZE)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def catalog(page, target, name, epoch, offset, cursors):
    require(page["targetId"] == target and page["epoch"] == epoch, "page scope")
    rows = page["threads"]
    expected = THREADS[offset : offset + SIZE]
    require(tuple(row["id"] for row in rows) == expected, "page membership/order")
    for i, row in enumerate(rows, offset):
        require(row["title"] == f"{name} / fixture {i:04}", "page source")
    require(page["loadedComplete"] is True and sorted(page["loadedIds"]) == list(expected), "loaded IDs")
    cursor = page["nextCursor"]
    if offset + SIZE < len(THREADS):
        require(isinstance(cursor, str) and cursor and cursor not in cursors, "continuation")
        cursors.add(cursor)
    else:
        require(cursor is None, "end of catalog")
    return cursor


def aggregate(payload, targets):
    groups = payload["items"]
    require(Counter(group["targetId"] for group in groups) == Counter(targets.keys()), "aggregate membership")
    epochs = {}
    for group in groups:
        target = group["targetId"]
        require(group["available"] is True and group["label"] == targets[target], "target availability")
        page = group["page"]
        epoch = page["epoch"]
        require(isinstance(epoch, str) and epoch, "missing epoch")
        catalog(page, target, targets[target], epoch, 0, set())
        epochs[target] = epoch
    return epochs


def transcript(payload, target, name, epoch, thread):
    require(
        (payload["targetId"], payload["epoch"], payload["threadId"]) == (target, epoch, thread),
        "transcript scope",
    )
    require(payload["nextCursor"] is None and len(payload["turns"]) == 1, "transcript extent")
    turn = payload["turns"][0]
    require(turn["id"] == "synthetic-turn" and len(turn["items"]) == 1, "message extent")
    item = turn["items"][0]
    require(
        item["id"] == "synthetic-message"
        and item["type"] == "agentMessage"
        and item["text"] == f"{name} / {thread}",
        "message source",
    )


async def read(client, path, params=None):
    response = await client.get(f"/api/v2/{path}", params=params)
    require(response.status_code == 200, f"HTTP {response.status_code}")
    return response.json()


async def traverse(client, targets, epochs):
    # Check the initial aggregate and, independently, all pages via the target route.
    require(aggregate(await read(client, "threads"), targets) == epochs, "aggregate epoch")
    found = set()
    for target, name in targets.items():
        path = f"targets/{target}/threads"
        params = {"limit": SIZE, "archived": "false", "search": ""}
        cursors = set()
        for offset in OFFSETS:
            page = await read(client, path, params)
            cursor = catalog(page, target, name, epochs[target], offset, cursors)
            if cursor:
                params["cursor"] = cursor
            for row in page["threads"]:
                thread = row["id"]
                response = await read(client, f"{path}/{thread}/transcript")
                transcript(response, target, name, epochs[target], thread)
                require((target, thread) not in found, "duplicate device read")
                found.add((target, thread))
    require(found == {(t, thread) for t in targets for thread in THREADS}, "device coverage")
    return found


async def exercise(app, origin, native):
    from soak_fixture import synthetic_targets

    runtime = app.state.connections
    clients = []
    reads = Counter()
    continuations = 0

    async def observe(response):
        nonlocal continuations
        request = response.request
        if request.method == "GET":
            path = request.url.path
            if path == "/api/v2/threads":
                reads["H111"] += 1
            elif path.endswith("/threads"):
                reads["H080"] += 1
                continuations += int("cursor" in request.url.params)
            else:
                require(path.endswith("/transcript"), "unexpected read")
                reads["H108"] += 1

    try:
        owners, clients, names, wires = await synthetic_targets(
            app, origin, USERS, len(THREADS), 600, observe=observe
        )
        require(
            len(owners) == USERS and len(names) == USERS * PER_OWNER and set(names.values()) == set(wires),
            "fixture size",
        )
        require(
            all(tuple(row["id"] for row in wire.rows) == THREADS for wire in wires.values()), "fixture IDs"
        )
        require(len(clients) == USERS * 2 and len(set(clients)) == len(clients), "fixture clients")
        require(len({devices[0][2].user_id for devices, _ in owners}) == USERS, "owner identity")
        epochs = {target: entry.manager.epoch for target, entry in runtime.active.items() if entry.online}
        require(epochs.keys() == names.keys(), "fixture connections")
        counts = Counter()
        devices_seen = set()
        per_owner = []
        for i, (devices, ids) in enumerate(owners):
            require(len(devices) == 2 and len(ids) == PER_OWNER, "owner scope")
            targets = {target: names[target] for target in ids}
            require(
                set(targets.values()) == {f"synthetic-target-{i}-{j}" for j in range(PER_OWNER)},
                "target ownership",
            )
            sizes = []
            for client, _, identity in devices:
                require(
                    identity.user_id == devices[0][2].user_id and identity.device_id not in devices_seen,
                    "device identity",
                )
                devices_seen.add(identity.device_id)
                found = await traverse(client, targets, {t: epochs[t] for t in targets})
                sizes.append(len(found))
                counts.update(found)
            per_owner.append(sizes)
        require(
            counts == Counter({(t, thread): 2 for t in names for thread in THREADS}), "coverage multiplicity"
        )
        require(
            native == {(name, thread) for name in names.values() for thread in THREADS}, "history coverage"
        )
        require(
            reads == {"H111": len(clients), "H080": len(names) * 2 * len(OFFSETS), "H108": counts.total()}
            and continuations == len(names) * 2 * (len(OFFSETS) - 1),
            "HTTP read counts",
        )
        return {
            "owners": len(owners),
            "devices": len(devices_seen),
            "targets": len(names),
            "distinctRawThreadIds": len(THREADS),
            "uniqueTargetThreadPairs": len(counts),
            "nativePairs": len(native),
            "pairsPerOwnerDevice": per_owner,
            "verifiedReads": dict(reads),
            "continuations": continuations,
        }
    finally:
        await runtime.close()
        for client in clients:
            await client.aclose()
        require(not runtime.active and not app.state.user_watchers, "fixture cleanup")


async def check(root):
    from codex_rc.server.config import ServerConfig
    from codex_rc.server.web import create_app
    from soak_fixture import _HistoryChannel

    origin = "https://localhost:6202"
    app = create_app(
        ServerConfig(root / "central.sqlite3", os.urandom(32), frozenset({origin}), root, root, root)
    )
    original = _HistoryChannel.request
    native = set()

    async def observed(channel, method, params):
        result = await original(channel, method, params)
        if method in {"thread/items/list", "thread/items/read"}:
            # The original fixture repeats the same body for every thread of one
            # target. Add its actual RPC thread at the simulator, before ASGI.
            for atom in result["data"]:
                item = atom["item"]
                require(item["text"] == channel.parent.name, "fixture message")
                item["text"] += " / " + params["threadId"]
                native.add((channel.parent.name, params["threadId"]))
        return result

    with patch.object(_HistoryChannel, "request", observed):
        async with asyncio.timeout(600):
            return await exercise(app, origin, native)


def main():
    from soak_metrics import build_context

    require(__debug__, "synthetic fixture requires assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", type=Path, required=True)
    args = parser.parse_args()
    args.result.parent.mkdir(parents=True, exist_ok=True)
    evidence = {
        "kind": "synthetic-ASGI-catalog-traversal",
        "complete": False,
        "started": time.time(),
        "build": build_context(),
        "probeSha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    started = time.monotonic()
    with os.fdopen(os.open(args.result, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
        try:
            with tempfile.TemporaryDirectory(dir=args.result.parent) as directory:
                evidence.update(asyncio.run(check(Path(directory))))
            require(build_context() == evidence["build"], "source changed during run")
            evidence["complete"] = True
        finally:
            evidence.update(elapsed=time.monotonic() - started, finished=time.time())
            print(json.dumps(evidence, sort_keys=True), file=stream)


if __name__ == "__main__":
    main()
