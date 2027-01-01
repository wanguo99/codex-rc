"""Measure each current named display option on an isolated H015 + H016 fixture."""

import asyncio
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from codex_rc.server.appearance import PersonalSettings
from fe11_preferences_pair import ListsOnly
from runtime_pair_targets import server
from rust_fixture import login, success


async def review(home, binary):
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
    omitted = ("chatSwipeLeft", "chatButtons", "planStageOrder")
    core = {k: v for k, v in full.items() if k not in omitted}
    async with ListsOnly(home / "alpha").listen() as host:
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        async with server(home, pin, binary) as (port, root, password):
            async with login(f"https://127.0.0.1:{port}", root, password) as client:
                previous = success(await client.get("appearance"))
                assert previous["revision"] == 0 and previous["settings"] is None
                for suffix in [(), *((key,) for key in omitted), omitted]:
                    settings = {**core, **{k: full[k] for k in suffix}}
                    request = {"revision": previous["revision"], "settings": settings}
                    response = await client.put("appearance", json=request)
                    current = success(await client.get("appearance"))
                    status = response.status_code
                    if status == 200:
                        assert current == response.json()
                        assert all(current["settings"].get(k) == v for k, v in settings.items())
                        assert current["revision"] == previous["revision"] + 1
                    else:
                        assert status == 422 and current == previous
                    print(
                        json.dumps(
                            {
                                "fields": list(suffix),
                                "status": status,
                                "before": previous["revision"],
                                "after": current["revision"],
                                "readback": True,
                            }
                        ),
                        flush=True,
                    )
                    previous = current
                    assert status == (422 if binary and suffix else 200)
                assert not host.frames


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve(strict=True) if sys.argv[1:] else None
    with TemporaryDirectory(prefix="fe11-") as work:
        asyncio.run(review(Path(work), binary))
