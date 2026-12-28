"""P5-03. Account-specific mute evidence and interrupted deletion recovery."""

from contextlib import closing
import json
import secrets
import sqlite3

from rust_diff import check, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, eventually, login, success
from test_rust_accounts import rotate
from test_rust_management import Management
from test_rust_scopes import appearance
from test_rust_workspace_frames import main


def opened(path):
    return closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True))


async def recovery(root, binary, dist, port):
    url = f"https://127.0.0.1:{port}"

    def start():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with Management(root).listen() as h:
        h.view = "cleanup"
        h.running = False
        with start() as (initial, cert, central):
            personal = central.with_name(central.name + ".personal.sqlite3")
            async with login(url, cert.parent, initial) as c:
                h.client = c
                view = await rotate(c, initial, secrets.token_urlsafe(24))
                link = success(await c.post(ENROLL, json=h.enrollment(False)))
                target = link["targetId"]
                h.base = "targets/" + target
                h.epoch = link["connectionEpoch"]
                await h.scan()
                await h.active({ACTIVE})
                scope = success(await c.get(h.base + "/preferences"))["scope"]
                settings = appearance(0, "dark")
                mute = dict(target=target, threadId=ACTIVE)
                offline = dict(target=target, threadId=SAVED)
                settings["settings"].update(mutedSessions=[mute, offline], sessionMenuActions=["goal"])
                success(await c.put("appearance", json=settings))
                user, workspace = view["user"]["id"], view["workspace"]["id"]
                with opened(personal) as db:
                    check(
                        db.execute("SELECT target,thread,scope FROM thread_mute_owners").fetchall()
                        == [(target, ACTIVE, scope)],
                        "only verified mute is bound",
                    )

        # Inject an interrupted journal in an isolated, stopped service.
        damaged = "{"
        preserved = json.dumps({"pins": [ACTIVE]})
        other, broken = "1" * 64, "2" * 64
        with opened(central) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            for account, data in (
                (scope, json.dumps({"manualRanks": {ACTIVE: 3, SAVED: 5}})),
                (other, preserved),
                (broken, damaged),
            ):
                db.execute(
                    "INSERT INTO central_preferences(target_id,workspace_id,user_id,account_scope,revision,data) VALUES(?,?,?,?,?,?)",
                    (target, workspace, user, account, 2, data),
                )
        with opened(personal) as db, db:
            for account in (broken, scope):
                db.execute(
                    "INSERT INTO thread_deletions(target,scope,thread,workspace,user,epoch,pending) VALUES(?,?,?,?,?,?,1)",
                    (target, account, ACTIVE, workspace, user, h.epoch),
                )
        calls = len(h.frames)
        with start():

            async def done():
                with opened(personal) as db:
                    return db.execute("SELECT count(*) FROM thread_deletions WHERE pending=0").fetchone() == (
                        2,
                    )

            await eventually(done, 8)
            with opened(central) as db:
                rows = {
                    account: (rev, data)
                    for account, rev, data in db.execute(
                        "SELECT account_scope,revision,data FROM central_preferences WHERE target_id=?",
                        (target,),
                    )
                }
                check(
                    rows[other] == (2, preserved) and rows[broken] == (2, damaged),
                    "unrelated and damaged preserved",
                )
                rev, data = rows[scope]
                check(rev == 3 and json.loads(data)["manualRanks"] == {SAVED: 5}, "rank-only cleanup")
            with opened(personal) as db:
                value = json.loads(db.execute("SELECT data FROM appearance").fetchone()[0])
                check(
                    value["revision"] == 2 and value["settings"]["mutedSessions"] == [offline],
                    "only owned mute removed",
                )
                check(
                    json.loads(db.execute("SELECT shortcuts FROM session_menus").fetchone()[0]) == ["goal"],
                    "menu unchanged",
                )
                check(
                    db.execute("SELECT count(*) FROM thread_mute_owners").fetchone() == (0,),
                    "ownership cleared",
                )
        check(len(h.frames) == calls and not h.calls("thread/delete"), "recovery never replays native work")


if __name__ == "__main__":
    main(__doc__, dict(recovery=recovery))
