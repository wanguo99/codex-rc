"""P5-08. Isolated stock appearance, persisted legacy upgrades and failure boundaries."""

import asyncio
from contextlib import closing
import json
import sqlite3

from codex_rc.server.appearance import DEFAULT_MENU_ORDER, LAYOUT_FIELDS
from rust_diff import check, start_python, start_rust
from rust_fixture import login, success
from test_rust_scopes import appearance
from test_rust_workspace_frames import main, profile


def full(revision):
    body = appearance(revision, "dark")
    body["settings"].update(
        chatWidth=65,
        statusFields=["connection", "git", "quota", "model", "resetTime", "effort"],
        renderAllMessages=True,
        notifications=["approval"],
        syncReading=False,
        pushFollowsPopup=True,
        terminalPasteEnter=True,
        mutedSessions=[dict(target=t, threadId="shared") for t in ("left", "right")],
        chatSwipeLeft="menu",
        chatButtons=[],
        planStageOrder="unfinished",
        sessionMenuOrder=list(DEFAULT_MENU_ORDER)[::-1],
        sessionMenuActions=["delete", "goal"],
    )
    return body


def personal(central):
    return central.with_name(central.name + ".personal.sqlite3")


def connect(path):
    return closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True))


async def layout(root, binary, dist, port):
    async with profile(root, binary, dist, port) as (owner, password, url, state, central):
        initial = full(0)
        view = success(await owner.put("appearance", json=initial))
        expected = initial["settings"] | dict(popupExceptions=[])
        check(view == dict(revision=1, settings=expected), "complete appearance response")
        async with login(url, state, password) as peer:
            check(success(await peer.get("appearance")) == view, "other device")
            old = appearance(1, "light")
            old["settings"]["popupExceptions"] = [dict(target="old", threadId="legacy")]
            legacy = success(await peer.put("appearance", json=old))
            for field in LAYOUT_FIELDS | {"mutedSessions"}:
                check(legacy["settings"][field] == expected[field], ("preserve omitted", field))
            check(legacy["settings"]["popupExceptions"] == [], "legacy exception not persisted")
            check(success(await owner.get("appearance")) == legacy, "persisted legacy update")
            check((await owner.put("appearance", json=old)).status_code == 409, "stale writer")
            for field, values in [
                ("chatWidth", [49, 101, None, True]),
                ("statusFields", [["model", "model"], ["unknown"]]),
                ("chatSwipeLeft", [None, "", "terminal", 1]),
                ("chatButtons", [None, ["plan", "plan"], ["terminal", "shell"], [1], "plan"]),
                ("mutedSessions", [None, [dict(target="", threadId="legacy")]]),
            ]:
                for value in values:
                    body = full(2)
                    body["settings"][field] = value
                    r = await owner.put("appearance", json=body)
                    check(r.status_code == 422, ("invalid field", field, r.status_code))
                    check(success(await peer.get("appearance")) == legacy, "invalid request did not commit")
            with connect(personal(central)) as db:

                def rows():
                    return db.execute(
                        "SELECT data,swipe_left,buttons FROM appearance JOIN chat_controls USING(workspace,user)"
                    ).fetchall()

                [(raw, direction, buttons)] = rows()
                check(not LAYOUT_FIELDS.intersection(json.loads(raw)["settings"]), "old-readable base")
                check(direction == "menu" and json.loads(buttons) == [], "dedicated chat row")
                for swipe, broken in [("bad", buttons), ("menu", "{"), ("menu", '["plan","plan"]')]:
                    with db:
                        db.execute("UPDATE chat_controls SET swipe_left=?,buttons=?", (swipe, broken))
                    for r in [await owner.get("appearance"), await peer.put("appearance", json=full(2))]:
                        check((r.status_code, r.json()["code"]) == (503, "HTTP_503"), "corrupt chat row")
                    check(rows() == [(raw, swipe, broken)], "no repair on read or write")
                with db:
                    db.execute("UPDATE chat_controls SET swipe_left=?,buttons=?", (direction, buttons))
            check(success(await owner.get("appearance")) == legacy, "old revision retained")
            clear = appearance(2, "dark")
            clear["settings"].update(mutedSessions=[], chatButtons=["terminal"], statusFields=[])
            after = success(await peer.put("appearance", json=clear))
            check(after["revision"] == 3 and after["settings"]["mutedSessions"] == [], "explicit unmute")
            check(after["settings"]["chatSwipeLeft"] == "menu", "independent swipe choice")
            check(after["settings"]["statusFields"] == [], "explicit empty status")
            check(success(await owner.get("appearance")) == after, "cross-device clear")


async def upgrade(root, binary, dist, port):
    async with profile(root, binary, dist, port) as (owner, password, url, state, central):
        legacy = full(0)
        del legacy["settings"]["chatSwipeLeft"], legacy["settings"]["chatButtons"]
        original = success(await owner.put("appearance", json=legacy))
    path = personal(central)
    with connect(path) as db, db:
        db.execute("DROP TABLE chat_controls")
        if binary:
            db.execute("PRAGMA user_version=7")
        before = db.execute("SELECT data FROM appearance").fetchall()
    if binary:
        raw = path.read_bytes()
        proc = await asyncio.create_subprocess_exec(
            str(binary),
            "-c",
            str(root / "test.toml"),
            "--check",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        check(await asyncio.wait_for(proc.wait(), 15) == 0, "read-only v7 preflight")
        check(path.read_bytes() == raw, "preflight must not upgrade")
    for iteration in range(2):
        service = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with service:
            async with login(url, state, password) as reader:
                restored = success(await reader.get("appearance"))
                if not iteration:
                    check(restored == original, "v7 layout, revision and defaults preserved")
                    with connect(path) as db:
                        if binary:
                            check(db.execute("PRAGMA user_version").fetchone() == (8,), "v8")
                        check(
                            db.execute("SELECT data FROM appearance").fetchall() == before, "unchanged base"
                        )
                        check(not db.execute("SELECT * FROM chat_controls").fetchall(), "no invented choice")
                    saved = success(await reader.put("appearance", json=full(1)))
                else:
                    check(restored == saved, "restarted v8 with explicit chat preferences")
                    check(restored["settings"]["chatButtons"] == [], "hidden after restart")


if __name__ == "__main__":
    main(__doc__, dict(layout=layout, upgrade=upgrade))
