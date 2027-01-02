"""Read three valid server-side values then exercise the normal dropdown."""

import asyncio, json, os, tempfile, sys
from pathlib import Path
from codex_rc.server.appearance import PersonalSettings
from plan_stages_pair import StageTarget
from runtime_pair_targets import server
from runtime_pair import probe
from rust_fixture import login, success, ENROLL


class Stages(StageTarget):
    sequence = ("earlier", "next", "current")


async def exercise(home, binary, order):
    body = PersonalSettings(
        theme="light",
        chatWidth=90,
        statusFields=["model"],
        renderAllMessages=False,
        autoInteractionPopup=True,
        terminalPasteEnter=False,
        confirmSystemPaste=True,
        planStageOrder=order,
    ).model_dump()
    body = {k: v for k, v in body.items() if k not in ("chatSwipeLeft", "chatButtons")}
    os.environ["RC_FE12_STAGE_SORT"] = order
    async with Stages(home / "alpha").listen() as host:
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        async with server(home, pin, binary) as (port, root, password):
            async with login(f"https://127.0.0.1:{port}", root, password) as client:
                item = success(await client.post(ENROLL, json={**host.enrollment(), "label": host.account}))
                assert item["state"] == "online" and item["connectionEpoch"]
                before = success(await client.get("appearance"))
                assert before["revision"] == 0
                stored = success(await client.put("appearance", json={"revision": 0, "settings": body}))
                assert stored["revision"] == 1 and stored["settings"]["planStageOrder"] == order
                assert stored == success(await client.get("appearance"))
                await probe("rust", port, root / "tls.crt", password, "fe12_sort_pair.mjs")
                assert stored == success(await client.get("appearance"))
                host.verify("rust")
                print(
                    json.dumps(
                        {"confirmed": order, "revisionBefore": 1, "revisionAfter": 1, "readOnlyTarget": True}
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    for order in ("forward", "unfinished", "reverse"):
        with tempfile.TemporaryDirectory(prefix="fe12-") as home:
            asyncio.run(exercise(Path(home), Path(sys.argv[1]).resolve(strict=True), order))
