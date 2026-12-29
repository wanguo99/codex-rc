"""P5-01/06. Ordered shortcuts and complete menu permutations."""

import asyncio
from contextlib import closing
import json
import sqlite3
from uuid import uuid4

from codex_rc.server.appearance import DEFAULT_MENU_ORDER
from rust_diff import check
from rust_fixture import login, success
from test_rust_scopes import appearance
from test_rust_roles import create
from test_rust_workspace_frames import first, main, profile, stream
from test_rust_workspace_presence import barrier, notice


async def menus(root, binary, dist, port):
    async with (
        profile(root, binary, dist, port) as (owner, password, url, state, central),
        login(url, state, password) as peer,
        stream(peer, state) as ws,
    ):
        await first(ws)
        view = success(await peer.get("appearance"))
        order = list(DEFAULT_MENU_ORDER)
        reverse = order[::-1]

        async def save(status=200, notify=False, revision=None, **fields):
            nonlocal view
            rev = view["revision"]
            body = appearance(rev if revision is None else revision, "dark")
            body["settings"].update(fields)
            r = await owner.put("appearance", json=body)
            check(r.status_code == status, (fields, r.status_code))
            if status == 200:
                view = success(r)
                check(view["revision"] == rev + 1, "revision")
            check(success(await peer.get("appearance")) == view, "atomic readback")
            if notify:
                await notice(ws, rev + 1)
            await barrier(ws)

        await save(sessionMenuOrder=order)
        check(
            view["settings"]["sessionMenuActions"] == ["plan", "goal", "children", "copyResume"], "defaults"
        )
        await save(notify=True, sessionMenuActions=reverse)
        await save(notify=True, sessionMenuOrder=reverse)
        check(view["settings"]["sessionMenuActions"] == reverse, "independent")
        await save(409, revision=1, sessionMenuActions=[])
        for bad in (None, "plan", [1], ["copyID"], ["terminal"], ["pin", "pin"], order + ["pin"]):
            await save(422, sessionMenuActions=bad)
        for bad in (None, [], "plan", order[:-1], order + ["pin"], order[:-1] + ["mute"], order[:-1] + ["x"]):
            await save(422, sessionMenuOrder=bad)
        await save(notify=True, sessionMenuActions=[])
        await save(syncReading=False)
        check(view["settings"]["sessionMenuActions"] == [], "explicit clear")
        check(view["settings"]["sessionMenuOrder"] == reverse, "legacy preservation")
        check(view["settings"]["planStageOrder"] == "reverse", "stage default")
        await save(notify=True, planStageOrder="forward")
        await save(syncReading=True)
        check(view["settings"]["planStageOrder"] == "forward", "old client keeps stage order")
        await save(planStageOrder="forward")
        await save(409, revision=1, planStageOrder="reverse")
        for bad in [None, 1, False, {}, [], "", "outstanding"]:
            await save(422, planStageOrder=bad)
        for value in ("unfinished", "reverse", "forward"):
            await save(notify=True, planStageOrder=value)
            check(view["settings"]["planStageOrder"] == value, "stage round trip")
        rev = view["revision"]
        a, b = await asyncio.gather(
            owner.put("appearance", json=appearance(rev, "dark")),
            peer.put("appearance", json=appearance(rev, "light")),
        )
        check(sorted([a.status_code, b.status_code]) == [200, 409], "single compare-and-swap winner")
        winner = success(a if a.status_code == 200 else b)
        check(
            winner["revision"] == rev + 1 and success(await peer.get("appearance")) == winner,
            "winner visible",
        )
        personal = central.with_name(central.name + ".personal.sqlite3")
        with closing(sqlite3.connect(personal.as_uri() + "?mode=rw", uri=True)) as db, db:
            (raw,) = db.execute("SELECT data FROM appearance").fetchone()
            data = json.loads(raw)
            check(
                {"sessionMenuActions", "sessionMenuOrder", "planStageOrder"}.isdisjoint(data["settings"]),
                "old-reader compatibility",
            )
            check(
                db.execute("SELECT stage_order FROM plan_preferences").fetchall() == [("forward",)],
                "dedicated stage storage",
            )
            data["revision"] += 1
            data["settings"]["chatWidth"] = 85
            db.execute("UPDATE appearance SET data=?", (json.dumps(data),))
        winner["revision"] += 1
        winner["settings"]["chatWidth"] = 85
        check(success(await owner.get("appearance")) == winner, "legacy writer preserves both personal menus")

        with closing(sqlite3.connect(personal.as_uri() + "?mode=rw", uri=True)) as db:
            data["settings"]["planStageOrder"] = "unfinished"
            with db:
                db.execute("UPDATE appearance SET data=?", (json.dumps(data),))
            check(success(await peer.get("appearance")) == winner, "side table has priority")
            with db:
                db.execute("DELETE FROM plan_preferences")
            check(
                success(await peer.get("appearance"))["settings"]["planStageOrder"] == "unfinished",
                "legacy inline",
            )
            view = winner
            await save(notify=True, planStageOrder="reverse")
            winner = view
            with db:
                db.execute("UPDATE plan_preferences SET stage_order='broken'")
            for reply in [
                await peer.get("appearance"),
                await owner.put("appearance", json=appearance(winner["revision"], "dark")),
            ]:
                check(
                    reply.status_code == 503 and reply.json()["code"] == "HTTP_503",
                    "invalid stage is not overwritten",
                )
            check(
                db.execute("SELECT stage_order FROM plan_preferences").fetchall() == [("broken",)],
                "no repair",
            )
            with db:
                db.execute("UPDATE plan_preferences SET stage_order='reverse'")
            check(success(await peer.get("appearance")) == winner, "old revision unchanged")

            def snapshot():
                return db.execute(
                    "SELECT data,shortcuts,action_order FROM appearance JOIN session_menus USING(workspace,user)"
                ).fetchall()

            [(raw, short, full)] = snapshot()
            for a, b in [
                ("{", full),
                (short, "{"),
                (short, json.dumps(order[:-1] + order[:1])),
                (json.dumps(["plan", "plan"]), full),
            ]:
                with db:
                    db.execute("UPDATE session_menus SET shortcuts=?,action_order=?", (a, b))
                for r in [
                    await peer.get("appearance"),
                    await owner.put("appearance", json=appearance(winner["revision"], "dark")),
                ]:
                    check(
                        (r.status_code, r.json()["code"], r.json()["detail"])
                        == (503, "HTTP_503", "个人设置暂时不可用。"),
                        "corrupt menu",
                    )
                check(snapshot() == [(raw, a, b)], "no repair or revision bump")


async def isolation(root, binary, dist, port):
    async with (
        profile(root, binary, dist, port) as (owner, password, url, state, central),
        login(url, state, password) as peer,
    ):
        identity = success(await owner.get("auth/session"))
        user = identity["user"]["id"]
        original = identity["workspace"]["id"]
        alternate = str(uuid4())
        empty = dict(revision=0, settings=None)
        body = appearance(0, "dark")
        body["settings"].update(
            planStageOrder="forward",
            sessionMenuActions=["goal"],
            sessionMenuOrder=list(DEFAULT_MENU_ORDER)[::-1],
        )
        saved = success(await owner.put("appearance", json=body))
        check(success(await peer.get("appearance")) == saved, "same principal")
        _, secret = await create(owner, url, state, "menu-reader")
        async with login(url, state, secret, "menu-reader") as other:
            check(success(await other.get("appearance")) == empty, "other user")
            success(await other.put("appearance", json=appearance(0, "light")))
            check(success(await peer.get("appearance")) == saved, "unrelated write")

        # A schema-25 owner has exactly one workspace. Rotate its synthetic ID
        # transactionally, retaining both sets of personal data on disk.
        def change_workspace(before, after):
            with closing(sqlite3.connect(central.as_uri() + "?mode=rw", uri=True)) as db, db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("BEGIN IMMEDIATE")
                db.execute("PRAGMA defer_foreign_keys=ON")
                for table, key in (("workspaces", "id"), ("memberships", "workspace_id")):
                    query = f"UPDATE {table} SET {key}=? WHERE {key}=?"
                    check(db.execute(query, (after, before)).rowcount == 1, "synthetic workspace")
                check(not db.execute("PRAGMA foreign_key_check").fetchall(), "membership intact")

        change_workspace(original, alternate)
        changed = success(await owner.get("auth/session"))
        check(changed["workspace"]["id"] == alternate and changed["user"]["id"] == user, "same user")
        check(success(await peer.get("appearance")) == empty, "different workspace")
        second = appearance(0, "light")
        second["settings"]["sessionMenuActions"] = []
        saved_second = success(await peer.put("appearance", json=second))
        check(saved_second["settings"]["sessionMenuActions"] == [], "second workspace")
        change_workspace(alternate, original)
        check(success(await owner.get("appearance")) == saved, "first workspace retained")


if __name__ == "__main__":
    main(__doc__, dict(menus=menus, isolation=isolation))
