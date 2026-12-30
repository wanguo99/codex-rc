"""H015/H016 on one private single-file program. No Web client, target or outside connection."""

import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
from tempfile import TemporaryDirectory

# Desktop arrays from b302558d:fe13_menus_pair.mjs, combined here with an explicit plan order.
ACTIONS = ("goal", "copyId", "unarchive", "plan", "details")
ORDER = (
    "copyResume",
    "mute",
    "rename",
    "search",
    "goal",
    "details",
    "plan",
    "children",
    "pin",
    "copyId",
    "delete",
    "unarchive",
)
LAYOUT = {"sessionMenuActions", "sessionMenuOrder", "planStageOrder", "chatSwipeLeft", "chatButtons"}
STARTS = (
    ("initial", "forward", "legacy", "staleLegacy", "staleFull", "null", "invalid"),
    ("restartForward", "reverse"),
    ("restartReverse",),
)
PREFIX = "INT appearance "
END = "INT appearance-END"


def base(theme):
    return dict(
        theme=theme,
        chatWidth=85,
        statusFields=["model", "effort", "permission"],
        renderAllMessages=False,
        autoInteractionPopup=True,
        terminalPasteEnter=False,
        confirmSystemPaste=True,
        popupExceptions=[],
        mutedSessions=[],
        pushFollowsPopup=False,
        syncReading=True,
        notifications=["approval", "question", "complete", "failure"],
    )


def view(revision):
    """Independent reference state after each committed edit."""
    if revision == 0:
        return dict(revision=0, settings=None)
    assert revision in (1, 2, 3)
    return dict(
        revision=revision,
        settings=dict(
            **base("light" if revision == 1 else "dark"),
            sessionMenuActions=list(ACTIONS),
            sessionMenuOrder=list(ORDER),
            chatSwipeLeft="menu",
            chatButtons=["terminal"],
            planStageOrder="reverse" if revision == 3 else "forward",
        ),
    )


def submission(name):
    if name in ("initial", "restartForward", "restartReverse"):
        return None
    if name in ("forward", "reverse"):
        revision = 0 if name == "forward" else 2
        return dict(revision=revision, settings=view(revision + 1)["settings"])
    if name in ("legacy", "staleLegacy"):
        return dict(revision=1, settings=base("dark" if name == "legacy" else "system"))
    if name == "staleFull":
        settings = dict(
            **base("system"),
            sessionMenuActions=list(reversed(ACTIONS)),
            sessionMenuOrder=list(reversed(ORDER)),
            chatSwipeLeft="plan",
            chatButtons=[],
            planStageOrder="reverse",
        )
        return dict(revision=1, settings=settings)
    if name in ("null", "invalid"):
        return dict(
            revision=2, settings=dict(**base("system"), planStageOrder=None if name == "null" else "other")
        )
    raise ValueError("Unknown retention input")


def same(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def stored(db, owner, expected):
    """Read all four tables in one snapshot, restricted to the actual user and workspace."""
    rows = db.execute(
        """
        SELECT a.data,m.shortcuts,m.action_order,p.stage_order,c.swipe_left,c.buttons
        FROM appearance a JOIN session_menus m USING(workspace,user)
        JOIN plan_preferences p USING(workspace,user) JOIN chat_controls c USING(workspace,user)
        WHERE a.workspace=? AND a.user=?
    """,
        owner,
    ).fetchall()
    if len(rows) != 1:
        return False
    raw, shortcuts, order, stage, swipe, buttons = rows[0]
    settings = expected["settings"]
    legacy = dict(
        revision=expected["revision"],
        statusFieldsVersion=2,
        settings={k: v for k, v in settings.items() if k not in LAYOUT},
    )
    return same(json.loads(raw), legacy) and same(
        dict(
            sessionMenuActions=json.loads(shortcuts),
            sessionMenuOrder=json.loads(order),
            planStageOrder=stage,
            chatSwipeLeft=swipe,
            chatButtons=json.loads(buttons),
        ),
        {k: settings[k] for k in LAYOUT},
    )


def check_disk(state, owner, expected):
    path = state / "central.sqlite3.personal.sqlite3"
    assert path.resolve() == path and path.is_file()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return stored(db, owner, expected)


async def step(group, name, writer, revision, status, clients, owner, state):
    expected = view(revision)
    body = submission(name)
    response = None
    if body is not None:
        response = await clients[writer - 1].put("appearance", json=body)
        assert "x-rc-stub" not in response.headers
    # Check before the first GET, so a later read-time repair cannot hide a partial write.
    storage = check_disk(state, owner, expected) if revision else None
    reads = [await client.get("appearance") for client in clients]
    assert all("x-rc-stub" not in r.headers for r in reads)
    revisions = [r.json().get("revision") if r.status_code == 200 else None for r in reads]
    assert all(n is None or type(n) is int for n in revisions)
    item = dict(
        group=group,
        stage=name,
        writer=writer,
        submitted=body["revision"] if body else None,
        omitted=sorted(LAYOUT - body["settings"].keys()) if body else None,
        h016=response.status_code if response is not None else None,
        ackExact=same(response.json(), expected)
        if response is not None and response.status_code == 200
        else None,
        h015=[r.status_code for r in reads],
        revisions=revisions,
        viewsExact=[r.status_code == 200 and same(r.json(), expected) for r in reads],
        storageExact=storage,
    )
    print(PREFIX + json.dumps(item), flush=True)
    assert item["h016"] == status and (status != 200 or item["ackExact"])
    assert all(item["viewsExact"]) and (revision == 0 or storage)


async def devices(group, index, url, state, password, owner):
    from rust_fixture import login, success

    async with login(url, state, password) as first, login(url, state, password) as second:
        clients = (first, second)
        sessions = [success(await c.get("auth/session")) for c in clients]
        assert sessions[0]["deviceId"] != sessions[1]["deviceId"]
        keys = [(item["workspace"]["id"], item["user"]["id"]) for item in sessions]
        assert keys[0] == keys[1] and (owner is None or keys[0] == owner)
        for name in STARTS[index]:
            await step(group, name, *EXPECT[name], clients, keys[0], state)
        return keys[0]


# Device (0 for reads only), expected committed revision, expected PUT status.
EXPECT = {
    "initial": (0, 0, None),
    "forward": (1, 1, 200),
    "legacy": (2, 2, 200),
    "staleLegacy": (1, 2, 409),
    "staleFull": (1, 2, 409),
    "null": (2, 2, 422),
    "invalid": (2, 2, 422),
    "restartForward": (0, 2, None),
    "reverse": (1, 3, 200),
    "restartReverse": (0, 3, None),
}


async def exercise(root, group):
    from batch_integrity_probe import reserve_port
    from models_probe import fresh
    from rollback_probe import BINARIES, profile, service
    from rust_contract import finish
    from rust_fixture import login, success

    (root / "known_hosts").touch(mode=0o600)
    port = reserve_port()
    url = f"https://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)
    async with fresh(group, root, port) as (initial, state):
        assert state == root / "state"
        async with login(url, state, initial) as client:
            success(
                await client.post("auth/password", json=dict(currentPassword=initial, newPassword=password))
            )
        owner = await devices(group, 0, url, state, password, None)
    for index in (1, 2):
        port = reserve_port()
        async with service(BINARIES[group], profile(root, "state", port)):
            await devices(group, index, f"https://127.0.0.1:{port}", state, password, owner)
    finish()
    print(END, flush=True)


if __name__ == "__main__":
    if not (
        __debug__
        and os.geteuid()
        and len(sys.argv) == 2
        and sys.argv[1] in tuple("ABCD")
        and Path.cwd() == Path("/lab")
        and Path.home() == Path("/r/home")
        and Path(__file__).resolve() == Path("/lab/preference_retention_probe.py")
        and (Path("/rc") / sys.argv[1]).is_file()
    ):
        raise SystemExit("Use preference_retention.py")
    os.umask(0o077)
    with TemporaryDirectory(dir="/r") as work:
        asyncio.run(exercise(Path(work), sys.argv[1]))
