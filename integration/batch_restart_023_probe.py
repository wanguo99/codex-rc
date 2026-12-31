"""Use only fresh synthetic instances and a SQLite backup of the two admitted batch members."""

import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory

from batch_integrity_probe import reserve_port
import integrity_022_cases as p3
from integrity_022_probe import snapshot, visible
from models_probe import fresh
from rollback_probe import BINARIES, profile, service
from rust_contract import finish
from rust_diff import private_environment
from rust_fixture import ENROLL, login, success
from test_rust_roles import online


async def run(root):
    port = reserve_port()
    saved = {}

    async def capture(t, peer, body, url, original):
        assert [r["state"] for r in original["items"]] == ["confirmed", "confirmed"]
        with closing(sqlite3.connect(root / "confirmed.db")) as backup:
            t.db.backup(backup)
        saved.update(path=url, op=body["items"][1]["operationId"], target=original["targetId"], epoch=t.epoch)

    p3.observe = capture
    password = secrets.token_urlsafe(24)
    async with p3.Project(root).listen() as host:
        async with fresh("D", root, port) as (initial, state):
            with closing(sqlite3.connect(state / "central.sqlite3")) as db:
                async with login(f"https://127.0.0.1:{port}", state, initial) as actor:
                    await p3.rotate(actor, initial, password)
                    async with login(f"https://127.0.0.1:{port}", state, password) as peer:
                        link = success(await actor.post(ENROLL, json=host.enrollment(False)))
                        await p3.batches(p3.Target(actor, host, db, link), peer, True)
        for case in ("confirmed", "awaiting_confirmation", "unknown"):
            folder = root / case
            shutil.copytree(
                state,
                folder,
                ignore=shutil.ignore_patterns(
                    "central.sqlite3", "central.sqlite3-shm", "central.sqlite3-wal", "central.sqlite3-journal"
                ),
            )
            shutil.copyfile(root / "confirmed.db", folder / "central.sqlite3")
            with closing(sqlite3.connect(folder / "central.sqlite3")) as db:
                with db:
                    assert (
                        db.execute(
                            "UPDATE central_operations SET state=?,updated_at=1 WHERE action='archive' AND operation_id=? AND state='confirmed'",
                            (case, saved["op"]),
                        ).rowcount
                        == 1
                    )
                original = snapshot(db)

                def read():
                    return db.execute(
                        "SELECT state FROM central_operations WHERE operation_id=?", (saved["op"],)
                    ).fetchone()[0]

                port = reserve_port()
                before = len(host.auth)
                async with service(BINARIES["D"], profile(root, case, port)):
                    startup = read()
                    async with login(f"https://127.0.0.1:{port}", folder, password) as client:
                        status = await online(client, host, saved["target"])
                        assert status["connectionEpoch"] and status["connectionEpoch"] != saved["epoch"]
                        result = await client.get(saved["path"])
                        assert "x-rc-stub" not in result.headers
                        presented = result.json()["items"][1]["state"] if result.status_code == 200 else None
                record = [
                    case,
                    startup,
                    read(),
                    original == snapshot(db),
                    result.status_code,
                    visible(result),
                    presented,
                    len(host.auth) - before,
                    len(host.calls("thread/archive")),
                    len(host.calls("thread/unarchive")),
                    len(host.responses),
                    len(host.calls("turn/start")),
                ]
                assert not host.unexpected
                print("RC023", json.dumps(record, separators=(",", ":")), flush=True)
    finish()


if __name__ == "__main__":
    assert __debug__ and os.geteuid() and sys.argv[1:] == ["D"]
    assert Path.cwd() == Path("/lab") and Path.home() == Path("/r/home") and Path("/rc/D").is_file()
    with TemporaryDirectory(dir="/r") as temp, private_environment(Path(temp)):
        asyncio.run(run(Path(temp)))
