"""Use a fresh synthetic account to compare the shipped Web payload and two optional v2 fields."""

import argparse
import asyncio
import json
from pathlib import Path
import subprocess
import tempfile

from codex_rc.server.appearance import AppearanceChange, DEFAULT_MENU_ORDER, default_session_menu_actions
from rust_cli import auth_check, free_port, start
from rust_fixture import login, success


async def observe(binary):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        config = home / "test.toml"
        config.write_text(f"port={port}\nconfig_dir='private'\nssh_direct_only=true\n", encoding="utf-8")
        config.chmod(0o600)
        root = home / "private"
        with start(binary, config) as initial:
            password = auth_check(url, root, initial)
            browser = subprocess.check_output(
                ["node", Path(__file__).with_name("probe-appearance.mjs")],
                input=json.dumps(dict(url=url, password=password)),
                text=True,
                timeout=120,
            )
            cases = json.loads(browser)
            for case in cases:
                if "skipped" in case:
                    continue
                settings = AppearanceChange.model_validate(case["body"]).settings
                assert {"sessionMenuActions", "sessionMenuOrder"} <= settings.model_fields_set
                assert settings.sessionMenuActions == default_session_menu_actions()
                assert settings.sessionMenuOrder == list(DEFAULT_MENU_ORDER)
            theme = next(case for case in cases if case["id"] == "F21-001")
            body = theme["body"]
            rows = {"stock": theme["status"]}
            fields = {"sessionMenuActions", "sessionMenuOrder"}
            async with login(url, root, password) as client:

                async def read():
                    return success(await client.get("appearance"))

                saved = await read()
                assert saved["revision"] == sum(case["status"] == 200 for case in cases)
                if saved["revision"] == 0:
                    assert saved["settings"] is None
                for omitted in ({"sessionMenuActions"}, {"sessionMenuOrder"}, fields):
                    payload = dict(
                        revision=saved["revision"],
                        settings={k: v for k, v in body["settings"].items() if k not in omitted},
                    )
                    AppearanceChange.model_validate(payload)
                    reply = await client.put("appearance", json=payload)
                    rows["without_" + "_".join(sorted(omitted))] = reply.status_code
                    current = await read()
                    if reply.is_success:
                        assert (
                            current["revision"] == saved["revision"] + 1
                            and current["settings"]["theme"] == "light"
                        )
                    else:
                        assert current == saved
                    saved = current
                # Compare a stale submission with and without new menu fields.
                # Both requests use the original revision and must leave the saved view untouched.
                assert saved["revision"] > body["revision"]
                for label, settings in (
                    ("stock", body["settings"]),
                    ("legacy", {k: v for k, v in body["settings"].items() if k not in fields}),
                ):
                    stale = dict(revision=body["revision"], settings=settings)
                    AppearanceChange.model_validate(stale)
                    reply = await client.put("appearance", json=stale)
                    rows["stale_" + label] = reply.status_code
                    assert not reply.is_success and await read() == saved
                # No request content, login information or error responses are published.
                observed = [
                    {key: case[key] for key in ("id", "key", "status", "revision", "skipped") if key in case}
                    for case in cases
                ]
                print(
                    json.dumps(
                        dict(status=rows, cases=observed, finalRevision=saved["revision"]), sort_keys=True
                    )
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    asyncio.run(observe(args.binary.resolve(strict=True)))
