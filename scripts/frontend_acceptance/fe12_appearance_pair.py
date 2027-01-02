"""Check current H015/H016 settings on a temporary service with one synthetic target.

Run from a candidate built with the same frontend/dist as the Rust binary.
No production host or imported user profile is accepted.
"""

import argparse
import asyncio
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from codex_rc.server.appearance import PersonalSettings
from plan_stages_pair import StageTarget
from runtime_pair import probe
from runtime_pair_targets import server
from rust_fixture import ENROLL, login, success


class Stages(StageTarget):
    sequence = ("earlier", "next", "current")


BUTTONS = ["plan", "terminal", "planMode"]
LAYOUT = ("chatSwipeLeft", "chatButtons", "planStageOrder")


def summary(view):
    return tuple(view["settings"][key] for key in LAYOUT)


async def exercise(client, check):
    initial = success(await client.get("appearance"))
    assert initial["revision"] == 0 and initial["settings"] is None
    defaults = PersonalSettings(
        theme="light",
        chatWidth=90,
        statusFields=["model"],
        renderAllMessages=False,
        autoInteractionPopup=True,
        terminalPasteEnter=False,
        confirmSystemPaste=True,
    ).model_dump()
    legacy = {
        k: v for k, v in defaults.items() if k not in (*LAYOUT, "sessionMenuActions", "sessionMenuOrder")
    }
    previous = initial

    async def put(patch, *, status=200):
        nonlocal previous
        revision = previous["revision"]
        body = {"revision": revision - int(status == 409), "settings": {**legacy, **patch}}
        response = await client.put("appearance", json=body)
        assert response.status_code == status
        actual = success(await client.get("appearance"))
        if status == 200:
            assert actual == response.json() and actual["revision"] == revision + 1
            assert all(actual["settings"].get(k) == v for k, v in body["settings"].items())
        else:
            assert actual == previous
        previous = actual
        return summary(actual)

    sample = ("menu", ["terminal"], "forward")
    assert await put(dict(zip(LAYOUT, sample, strict=True))) == sample
    check("FE12.H016.full", "完整聊天布局和阶段排序在同一修订保存，H015 读回与回执一致")
    assert await put({"theme": "dark"}) == sample
    check("W24-788.omitted", "旧客户端更改主题时省略菜单、方向、聊天按钮和阶段排序，保留已确认的三个布局字段")
    assert await put({"chatSwipeLeft": "plan"}) == ("plan", ["terminal"], "forward")
    assert await put({"chatButtons": []}) == ("plan", [], "forward")
    assert await put({"theme": "dark"}) == ("plan", [], "forward")
    check("FE12.H016.empty", "单独修改方向保留按钮，显式清空按钮后旧客户端省略字段仍保留空列表")
    for bad in [
        {"chatSwipeLeft": "other"},
        {"chatSwipeLeft": None},
        {"chatButtons": ["invalid"]},
        {"chatButtons": ["terminal", "terminal"]},
        {"chatButtons": None},
        {"planStageOrder": "invalid"},
    ]:
        await put(bad, status=422)
    check("FE12.H016.invalid", "六次非法值、空值或重复按钮均返回 422，独立读回的内容和修订未变")
    await put(dict(zip(LAYOUT, sample, strict=True)), status=409)
    check("FE12.H016.conflict", "旧修订写入返回 409，重新读取后前一版本仍完整")
    assert await put({"chatButtons": BUTTONS, "planStageOrder": "reverse"}) == ("plan", BUTTONS, "reverse")
    assert previous["revision"] == 6
    return previous["revision"]


async def run(home, binary, narrow):
    checks = []

    def check(ident, scope):
        line = sys._getframe(1).f_lineno
        checks.append(
            {
                "id": ident,
                "scope": scope,
                "check": f"scripts/frontend_acceptance/fe12_appearance_pair.py:{line}",
            }
        )

    stream = StringIO()
    try:
        async with Stages(home / "alpha").listen() as target:
            pin = home / "known_hosts"
            pin.write_bytes((target.root / "known_hosts").read_bytes())
            pin.chmod(0o600)
            async with server(home, pin, binary) as (port, root, password):
                async with login(f"https://127.0.0.1:{port}", root, password) as client:
                    record = success(
                        await client.post(ENROLL, json={**target.enrollment(), "label": target.account})
                    )
                    assert record["state"] == "online" and record["connectionEpoch"]
                    before = await exercise(client, check)
                    mode = "rust" if binary else "python"
                    with redirect_stdout(stream):
                        await probe(
                            mode, port, root / "tls.crt", password, "fe12_appearance_pair.mjs", narrow=narrow
                        )
                    latest = success(await client.get("appearance"))
                    assert latest["revision"] == before + 5 and summary(latest) == (
                        "menu",
                        ["terminal"],
                        "forward",
                    )
                    check("FE12.H015.peer", "独立设备读回四次切换顺序和一次保存交互后的最终修订与三个布局值")
                    target.verify(mode)
                    check(
                        "FE12.H016.native", "仅合成目标读取与阶段更新，无消息、审批、目标修改或额外原生操作"
                    )
    except Exception:
        if stream.getvalue():
            partial = json.loads(stream.getvalue())
            partial.setdefault("failed", "native")
            partial["serviceChecks"] = checks
            print(json.dumps(partial, ensure_ascii=False))
        raise
    result = json.loads(stream.getvalue())
    result["serviceChecks"] = checks
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions must be enabled")
    executable = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with TemporaryDirectory(prefix="fe12-") as folder:
        asyncio.run(run(Path(folder), executable, args.narrow))
