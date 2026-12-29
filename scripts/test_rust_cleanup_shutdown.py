"""F07-043. Stop an owned disposable process while a deletion journal is busy."""

import asyncio
import secrets
import signal

from rust_diff import check, start_python, start_rust
from rust_fixture import ACTIVE, ENROLL, eventually, login, success
from test_rust_accounts import rotate
from test_rust_crash import own_child
from test_rust_management import Management
from test_rust_preference_cleanup import opened
from test_rust_workspace_frames import main


async def draining(root, binary, dist, port):
    def start():
        return start_rust(root, port, binary) if binary else start_python(root, port, dist)

    async with Management(root).listen() as host:
        host.running = False
        host.pending = None
        with own_child(start(), root, binary) as (child, initial, cert, central):
            personal = central.with_name(central.name + ".personal.sqlite3")
            async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                link = success(await actor.post(ENROLL, json=host.enrollment(False)))
                target, epoch = link["targetId"], link["connectionEpoch"]
                host.base, host.client, host.epoch = "targets/" + target, actor, epoch
                await host.scan()
                await host.active({ACTIVE})
                path = host.base + "/preferences"
                scope = success(await actor.get(path))["scope"]
                body = dict(connectionEpoch=epoch, scope=scope, revision=0, data=dict(pins=[ACTIVE]))
                check(success(await actor.patch(path, json=body))["revision"] == 1, "initial preference")
                with opened(personal) as db:
                    db.execute("BEGIN IMMEDIATE")
                    host.loaded.clear()
                    host.saved.discard(ACTIVE)
                    await host.emit("thread/deleted", threadId=ACTIVE)

                    async def received():
                        page = success(await actor.get(host.base + "/active-threads"))
                        return page["epoch"] == epoch and not page["loadedIds"]

                    await eventually(received)
                    auth = len(host.auth)
                    if binary:
                        child.send_signal(signal.SIGTERM)
                    else:
                        child.stdin.close()
                    await asyncio.sleep(0.2)
                    check(child.poll() is None, "shutdown abandoned pending cleanup")
                    db.rollback()
                    check(await asyncio.to_thread(child.wait, timeout=8) == 0, "clean shutdown")
                check(len(host.auth) == auth, "no reconnect while draining")
        with opened(personal) as db:
            row = db.execute(
                "SELECT pending FROM thread_deletions WHERE target=? AND scope=? AND thread=?",
                (target, scope, ACTIVE),
            ).fetchone()
            check(row in [(0,), (1,)], "deletion journal must survive shutdown")
        # A committed journal may be drained at shutdown or by the next
        # process. Neither case may replay the native deletion or bump twice.
        with start():

            async def done():
                with opened(personal) as db:
                    return db.execute(
                        "SELECT pending FROM thread_deletions WHERE target=? AND scope=? AND thread=?",
                        (target, scope, ACTIVE),
                    ).fetchone() == (0,)

            await eventually(done, 8)
            with opened(central) as db:
                row = db.execute(
                    "SELECT revision,data FROM central_preferences WHERE target_id=? AND account_scope=?",
                    (target, scope),
                ).fetchone()
                check(row and row[0] == 2 and ACTIVE not in row[1], "exactly one removal")
        check(not host.calls("thread/delete") and not host.calls("turn/interrupt"), "no native writes")


if __name__ == "__main__":
    main(__doc__, dict(draining=draining))
