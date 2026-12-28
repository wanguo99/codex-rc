"""P5-01. Ordered shortcuts and complete menu permutations."""

from codex_rc.server.appearance import DEFAULT_MENU_ORDER
from rust_diff import check
from rust_fixture import login, success
from test_rust_scopes import appearance
from test_rust_workspace_frames import first, main, profile, stream
from test_rust_workspace_presence import barrier, notice


async def menus(root, binary, dist, port):
    async with (
        profile(root, binary, dist, port) as (owner, password, url, state, _),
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


if __name__ == "__main__":
    main(__doc__, dict(menus=menus))
