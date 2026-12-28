"""P3-01. Compare two synthetic devices on an isolated SSH pending request."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, eventually, login, question, success
from test_rust_accounts import rotate
from test_rust_admission import refused
from test_rust_confirmation import Channel, ConfirmHost


async def revisions(t, peer):
    host = t.host
    path = t.interactions
    # Establish scan health explicitly before checking the completeness bit.
    success(await t.client.post(t.base + "/scan"))
    dormant = t.base + "/threads/" + SAVED + "/interactions"
    history = success(await peer.get(dormant))
    check(not history["attached"] and not history["pending"], "read woke saved history")
    initial = question()
    await host.inject(initial)
    first = await eventually(t.pending)
    await host.inject(initial)
    (other,) = success(await peer.get(path))["pending"]
    check(
        first["key"] == other["key"] and first["contextVersion"] != other["contextVersion"], "device binding"
    )
    check(await t.pending() == first, "exact replay revised the card")
    url = path + "/" + first["key"] + "/responses"

    def answer(card):
        return t.body(answers={"value": ["First"]}, contextVersion=card["contextVersion"])

    wrong = answer(first)
    refused(await peer.post(url, json=wrong), "INTERACTION_CHANGED")
    await t.state(wrong, "rejected")
    replacement = question()
    replacement["params"]["itemId"] = "changed-executable-id"
    await host.inject(replacement)

    async def revised():
        updated = await t.pending()
        return updated if updated and updated["contextVersion"] != first["contextVersion"] else None

    card = await eventually(revised)
    check(card["key"] == first["key"] and card["questions"] == first["questions"], "public identity")
    stale = answer(first)
    refused(await t.client.post(url, json=stale), "INTERACTION_CHANGED")
    await t.state(stale, "rejected")
    check(not host.responses and await t.pending() == card, "rejection closed revised prompt")

    async def index(keys):
        page = success(await peer.get(t.base + "/pending"))
        (row,) = page["items"]
        check(
            page["complete"] and row["threadId"] == ACTIVE,
            ("index incomplete", page["complete"], row["pendingUncertain"], row["attached"]),
        )
        check(row["pendingCount"] == 1 and row["pendingKeys"] == keys, "submitted keys or duplicate")
        check("questions" not in row and "contextVersion" not in row, "index leaked card")

    await index([card["key"]])
    body = answer(card)
    check(success(await t.client.post(url, json=body))["state"] == "awaiting_confirmation", "pending receipt")
    await index([])
    t.age(body, 61)
    receipt = await t.state(body, "unknown")
    check(success(await t.client.post(url, json=body)) == receipt, "unknown retried")
    locked = await t.pending()
    check(locked["submitted"] and locked["contextVersion"] is None, "unknown unlocked")
    await host.resolved(initial["id"])
    await t.cleared()
    await t.durable(body, "confirmed")
    check(not success(await peer.get(t.base + "/pending"))["items"], "stale attention")
    check(len(host.responses) == 1 and len(host.calls("thread/resume")) == 1, "duplicate delivery")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with ConfirmHost(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, path), closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            async with login(url, cert.parent, initial) as actor:
                password = secrets.token_urlsafe(24)
                await rotate(actor, initial, password)
                async with login(url, cert.parent, password) as peer:
                    t = Channel(
                        actor,
                        host,
                        db,
                        success(await actor.post(ENROLL, json=host.enrollment(remember=False))),
                    )
                    await t.attach()
                    await revisions(t, peer)
    print("PASS", "Rust" if binary else "Python", "pending revisions and two-device receipts", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
