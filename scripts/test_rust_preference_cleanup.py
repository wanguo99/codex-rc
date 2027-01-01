"""P5-03/09. Account-specific mute evidence and interrupted deletion recovery."""

from contextlib import closing
import json
import secrets
import sqlite3
from uuid import uuid4

from rust_diff import check, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, SAVED, eventually, login, success
from test_rust_accounts import rotate
from test_rust_management import Management, body
from test_rust_preferences import Directory
from test_rust_push_delivery import mute_owners, save
from test_rust_roles import create, online
from test_rust_scopes import appearance
from test_rust_workspace_frames import first, main, profile, stream
from test_rust_workspace_presence import barrier, notice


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
            for account, thread in ((scope, ACTIVE), (scope, SAVED), (other, ACTIVE)):
                db.execute(
                    "INSERT INTO thread_terminals VALUES (?,?,?,?,1,?,'idle',1)",
                    (target, "test-binding", thread, account, "a" * 32),
                )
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
                check(
                    set(db.execute("SELECT scope,thread FROM thread_terminals"))
                    == {(scope, SAVED), (other, ACTIVE)},
                    "only the deleted account and thread lose terminal metadata",
                )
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


async def ranks(root, binary, dist, port):
    async with Directory(root / "l").listen() as left, Directory(root / "r").listen() as right:
        hosts = (left, right)
        (root / "known_hosts").write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        right.threads, right.saved = left.threads.copy(), left.saved.copy()
        a, b = left.threads[:2]
        async with profile(root, binary, dist, port) as (c, password, url, state, central):
            async with login(url, state, password) as peer:
                paths, targets = [], []
                for i, h in enumerate(hosts):
                    link = success(await c.post(ENROLL, json=h.enrollment(False)))
                    target = link["targetId"]
                    paths.append(f"targets/{target}/preferences")
                    pref = success(await c.get(paths[i]))
                    targets.append(
                        dict(
                            targetId=target,
                            connectionEpoch=link["connectionEpoch"],
                            scope=pref["scope"],
                            revision=0,
                            positions={a: i * 2, b: i * 2 + 1},
                        )
                    )
                x, y = success(await c.patch("session-order", json=dict(pinned=False, targets=targets)))
                body = dict(
                    scope=x["scope"],
                    connectionEpoch=x["epoch"],
                    revision=x["revision"],
                    data=dict(manualOrder=[]),
                )
                before = success(await c.patch(paths[0], json=body))
                check(before["manualRanks"] == {a: 0, b: 1}, "rank-only references")
                check(not any(before["data"].values()), "no legacy references")
                left.saved.remove(a)
                await left.emit("thread/deleted", threadId=a)

                async def cleaned():
                    view = success(await peer.get(paths[0]))
                    return view if view.get("manualRanks") == {b: 1} else None

                result = await eventually(cleaned)
                check(result["revision"] == before["revision"] + 1, "single cleanup revision")
                check(success(await peer.get(paths[1])) == y, "other target untouched")
                check(not any(h.calls("thread/delete") for h in hosts), "no native write")


async def ownership(root, binary, dist, port):
    """F22-026. Reuse native thread IDs across accounts on the same SSH target."""
    async with (
        Management(root).listen() as h,
        profile(root, binary, dist, port) as (owner, password, url, state, central),
        login(url, state, password) as peer,
    ):
        personal = central.with_name(central.name + ".personal.sqlite3")
        first_account, second_account = h.account, "second-synthetic-account"
        second_id = str(uuid4())
        h.loaded = {SAVED, ACTIVE}

        async def verified(client, link):
            h.client, h.base, h.epoch = client, "targets/" + link["targetId"], link["connectionEpoch"]
            await h.scan()
            await h.active(h.loaded)
            identity = success(await client.get("auth/session"))
            prefs = success(await client.get(h.base + "/preferences"))
            check(prefs["epoch"] == h.epoch and prefs["scope"], "verified account in this epoch")
            return identity["user"]["id"], identity["workspace"]["id"], link["targetId"], prefs["scope"]

        async def disconnect():
            success(await h.client.post(h.base + "/disconnect", json={"connectionEpoch": h.epoch}))

        link = success(await owner.post(ENROLL, json=h.enrollment(False)))
        user, workspace, target, first_scope = await verified(owner, link)
        same = dict(target=target, threadId=SAVED)
        offline = dict(target=target, threadId=ACTIVE)
        added = dict(target=target, threadId=second_id)
        original = (user, workspace, target, SAVED, first_scope)
        await save(owner, mutedSessions=[same])
        check(mute_owners(central) == [original], "first account owns the verified mute")

        _, secret = await create(owner, url, state, "other-reader")
        async with login(url, state, secret, "other-reader") as other:
            # The second Web user has an independent binding to the same SSH login.
            # A copied target ID in offline settings must not inherit the first user's proof.
            other_link = success(await other.post(ENROLL, json=h.enrollment(False)))
            uid, space, own_target, scope = await verified(other, other_link)
            check(uid != user and own_target != target, "distinct Web owners and targets")
            independent = (uid, space, own_target, SAVED, scope)
            untouched = await save(other, mutedSessions=[same, dict(target=own_target, threadId=SAVED)])
            await disconnect()
            check(await verified(owner, link) == (user, workspace, target, first_scope), "original binding")
            await disconnect()
            await save(peer, mutedSessions=[same, offline])
            check(set(mute_owners(central)) == {original, independent}, "no offline attribution")

            async def reconnect(account, *, blocker=None):
                previous = h.epoch
                h.account = account
                # Publish the new account's directory only after the SSH handshake.
                h.loaded.clear()
                h.saved.clear()
                connected = await online(owner, h, target)
                if blocker is not None:
                    blocker.rollback()
                h.loaded = {SAVED, ACTIVE, second_id}
                h.saved = h.loaded.copy()
                current = await verified(owner, connected)
                check(h.epoch != previous and current[:3] == (user, workspace, target), "same Web target")
                return current[3]

            async def cleaned(thread, account, epoch):
                async def finished():
                    with opened(personal) as db:
                        return db.execute(
                            "SELECT user,workspace,epoch,pending FROM thread_deletions "
                            "WHERE target=? AND scope=? AND thread=?",
                            (target, account, thread),
                        ).fetchone() == (user, workspace, epoch, 0)

                await eventually(finished)
                check(success(await other.get("appearance")) == untouched, "other Web user unchanged")

            async def deleted(thread, account):
                if thread == SAVED:
                    path = f"{h.base}/threads/{thread}"
                    receipt = success(
                        await owner.request("DELETE", path, json=body(h) | {"confirmId": thread})
                    )
                    check(receipt["state"] == "confirmed", "synthetic delete confirmed")
                else:
                    h.loaded.remove(thread)
                    h.saved.remove(thread)
                    await h.emit("thread/deleted", threadId=thread)
                await cleaned(thread, account, h.epoch)

            second_scope = await reconnect(second_account)
            check(second_scope != first_scope, "native account changed")
            current = await save(owner, mutedSessions=[same, offline, added])
            second_owner = (user, workspace, target, second_id, second_scope)
            expected = {original, independent, second_owner}
            check(set(mute_owners(central)) == expected, "only new membership takes the new account")
            await deleted(SAVED, second_scope)
            await deleted(ACTIVE, second_scope)
            check(success(await peer.get("appearance")) == current, "same ID and offline mute preserved")
            check(set(mute_owners(central)) == expected, "no ownership reassignment or loss")

            await disconnect()
            check(await reconnect(first_account) == first_scope, "original account restored")
            async with stream(peer, state) as page, stream(other, state) as outside:
                check(list(await first(page)) == [target], "owner's current target")
                check(not await first(outside), "other user's binding remains disconnected")
                await deleted(ACTIVE, first_scope)
                await barrier(page, outside)
                check(success(await peer.get("appearance")) == current, "offline mute remains unowned")
                await deleted(SAVED, first_scope)
                current["revision"] += 1
                await notice(page, current["revision"])
                await barrier(page, outside)
            current["settings"]["mutedSessions"] = [offline, added]
            check(success(await peer.get("appearance")) == current, "only original mute removed once")
            retained = {independent, second_owner}
            check(set(mute_owners(central)) == retained, "only matching evidence removed")

            # Delay the first account's deletion until the second account is online.
            # Wait for the event to leave the active list before severing the old link.
            old_epoch = h.epoch
            await h.active({second_id})
            with opened(personal) as blocker:
                blocker.execute("BEGIN IMMEDIATE")
                h.loaded.remove(second_id)
                h.saved.remove(second_id)
                await h.emit("thread/deleted", threadId=second_id)

                async def received():
                    active = success(await owner.get(h.base + "/active-threads"))
                    return active["epoch"] == old_epoch and not active["loadedIds"]

                await eventually(received)
                await disconnect()
                restored = await reconnect(second_account, blocker=blocker)
            check(restored == second_scope, "second account restored")
            await cleaned(second_id, first_scope, old_epoch)
            check(success(await peer.get("appearance")) == current, "delayed cleanup kept second mute")
            check(set(mute_owners(central)) == retained, "deletion retained its original scope")

            # The stale catalog lists SAVED again, but the second account's marker must win.
            stale = appearance(current["revision"], "light")
            stale["settings"]["mutedSessions"] = [same, offline]
            check((await peer.put("appearance", json=stale)).status_code == 409, "deleted mute refused")
            check(success(await owner.get("appearance")) == current, "rejected replacement is atomic")
            check(set(mute_owners(central)) == retained, "rejected edit retains ownership")
            await deleted(second_id, second_scope)
            current["revision"] += 1
            current["settings"]["mutedSessions"] = [offline]
            check(success(await peer.get("appearance")) == current, "event clears second mute only")
            check(mute_owners(central) == [independent], "other user's verified mute survives")
            check(h.calls("thread/delete") == [{"threadId": SAVED}] * 2, "one delete per account")


if __name__ == "__main__":
    main(__doc__, dict(recovery=recovery, ranks=ranks, ownership=ownership))
