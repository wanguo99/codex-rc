"""Exercise the stock workbench on fresh loopback SSH and App Server fixtures."""

import argparse
import asyncio
from contextlib import AsyncExitStack
import json
from pathlib import Path
import tempfile

from codex_rc.server.session_order import SessionOrderWrite
from rust_cli import auth_check, free_port, start
from rust_fixture import ACTIVE, SAVED, ENROLL, PIN_SETTING, Fixture, login, success


class OrderFixture(Fixture):
    def meta(self, thread):
        return {**super().meta(thread), "name": self.account + (" first" if thread == ACTIVE else " second")}


async def browser(url, password, mobile):
    process = await asyncio.create_subprocess_exec(
        "node",
        Path(__file__).with_name("probe-order.mjs"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        result, _ = await asyncio.wait_for(
            process.communicate(json.dumps(dict(url=url, password=password, mobile=mobile)).encode()), 60
        )
        assert process.returncode == 0
        return json.loads(result)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


async def observe(binary, count):
    with tempfile.TemporaryDirectory() as tmp:
        async with AsyncExitStack() as stack:
            home = Path(tmp)
            port = free_port()
            url = f"https://127.0.0.1:{port}"
            root = home / "private"
            cfg = home / "test.toml"
            cfg.write_text(
                f"port={port}\nconfig_dir='private'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n",
                encoding="utf-8",
            )
            cfg.chmod(0o600)
            fixtures = []
            for label in ["alpha", "beta"][:count]:
                host = OrderFixture(home / label)
                host.account = label
                host.pending = None
                host.running = False
                host.loaded.clear()
                host.saved = {SAVED, ACTIVE} if count == 1 else {SAVED}
                fixtures.append(await stack.enter_async_context(host.listen()))
            pin = home / "known_hosts"
            pin.write_bytes(b"".join((host.root / "known_hosts").read_bytes() for host in fixtures))
            pin.chmod(0o600)
            with start(binary, cfg) as initial:
                password = auth_check(url, root, initial)
                async with login(url, root, password) as client:
                    targets = {}
                    titles = {}
                    for host in fixtures:
                        data = success(
                            await client.post(ENROLL, json={**host.enrollment(), "label": host.account})
                        )
                        assert data["state"] == "online"
                        targets[data["targetId"]] = host.saved
                        for thread in host.saved:
                            titles[data["targetId"], thread] = host.meta(thread)["name"]
                    assert len(targets) == count

                    async def read():
                        return {
                            target: success(await client.get(f"targets/{target}/preferences"))
                            for target in targets
                        }

                    original = await read()
                    for mobile in [False, True]:
                        result = await browser(url, password, mobile)
                        change = SessionOrderWrite.model_validate(result.pop("payload"))
                        assert not change.pinned
                        assert {item.targetId: set(item.positions) for item in change.targets} == targets
                        moved = {
                            position: titles[item.targetId, thread]
                            for item in change.targets
                            for thread, position in item.positions.items()
                        }
                        assert [moved[1], moved[0]] == result.pop("before")
                        assert result["rereads"] == count
                        for item in change.targets:
                            old = original[item.targetId]
                            assert old["writable"] and old["epoch"] == item.connectionEpoch
                            assert old["scope"] == item.scope and old["revision"] == item.revision
                        assert await read() == original
                        assert not any(
                            h.calls(m)
                            for h in fixtures
                            for m in ("thread/resume", "thread/start", "turn/start", "turn/steer")
                        )
                        assert not any(h.responses for h in fixtures)
                        print(
                            json.dumps(
                                dict(
                                    targets=count,
                                    gesture="drag" if mobile else "keyboard",
                                    reversed=True,
                                    unchanged=True,
                                    **result,
                                ),
                                sort_keys=True,
                            ),
                            flush=True,
                        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    for size in (1, 2):
        asyncio.run(observe(args.binary.resolve(strict=True), size))
