"""Synthetic H015/H016 and prints only status, revision, closed enum, no user information."""

import asyncio, json, sys, tempfile
from pathlib import Path
from codex_rc.server.appearance import PersonalSettings
from fe11_preferences_pair import ListsOnly
from runtime_pair_targets import server
from rust_fixture import login, success


async def direct(home, binary):
    full = PersonalSettings(
        theme="light",
        chatWidth=90,
        statusFields=["model"],
        renderAllMessages=False,
        autoInteractionPopup=True,
        terminalPasteEnter=False,
        confirmSystemPaste=True,
        chatButtons=["terminal"],
        chatSwipeLeft="menu",
        planStageOrder="forward",
    ).model_dump()
    extra = ("chatSwipeLeft", "chatButtons", "planStageOrder")
    core = {k: v for k, v in full.items() if k not in extra}
    async with ListsOnly(home / "alpha").listen() as host:
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        async with server(home, pin, binary) as (port, root, password):
            async with login(f"https://127.0.0.1:{port}", root, password) as client:
                previous = success(await client.get("appearance"))
                assert previous["revision"] == 0 and previous["settings"] is None
                for code, special, expected in [
                    ("base", {}, 200),
                    ("swipe", {"chatSwipeLeft": "menu"}, 422),
                    ("buttons", {"chatButtons": ["terminal"]}, 422),
                    ("order", {"planStageOrder": "forward"}, 200),
                    ("combined", {k: full[k] for k in extra}, 422),
                    ("omitAfterForward", {}, 200),
                    ("stale", {"planStageOrder": "reverse"}, 409),
                    ("unfinished", {"planStageOrder": "unfinished"}, 200),
                    ("invalid", {"planStageOrder": "not-order"}, 422),
                    ("reverse", {"planStageOrder": "reverse"}, 200),
                ]:
                    settings = {**core, **special}
                    target = previous["revision"] - int(code == "stale")
                    request = {"revision": target, "settings": settings}
                    response = await client.put("appearance", json=request)
                    after = success(await client.get("appearance"))
                    status = response.status_code
                    stage = after["settings"].get("planStageOrder")
                    print(
                        json.dumps(
                            dict(
                                case=code,
                                status=status,
                                before=previous["revision"],
                                after=after["revision"],
                                stage=stage,
                                unchanged=after == previous,
                            )
                        ),
                        flush=True,
                    )
                    assert status == expected, code
                    if 200 == status:
                        assert after == response.json() and after["revision"] == previous["revision"] + 1
                        assert all(after["settings"].get(k) == v for k, v in settings.items())
                        if code == "omitAfterForward":
                            assert stage == "forward"
                    else:
                        assert after == previous
                    previous = after
        assert not host.frames


with tempfile.TemporaryDirectory(prefix="fe12-") as work:
    asyncio.run(direct(Path(work), Path(sys.argv[1]).resolve(strict=True)))
