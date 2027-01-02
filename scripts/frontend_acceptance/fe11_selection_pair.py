"""Same web user, two independent devices and two pinned SSH fixtures with a shared thread ID."""

import argparse
import asyncio
from contextlib import AsyncExitStack
from pathlib import Path
import tempfile

from runtime_pair import probe
from runtime_pair_targets import LABELS, Scenario, server, wait_for_active_catalog
from rust_fixture import ACTIVE, login, success
from task_fixture_pair import TaskTarget


async def run(home, binary, narrow):
    async with AsyncExitStack() as stack:
        hosts = []
        for label in LABELS:
            host = TaskTarget(home / label)
            host.account = host.title = label
            host.text = label + " paired message"
            hosts.append(await stack.enter_async_context(host.listen()))
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        url = f"https://127.0.0.1:{port}"
        client = await stack.enter_async_context(login(url, root, password))
        scenario = Scenario(client, hosts)
        await scenario.enroll()
        if not binary:
            await wait_for_active_catalog(stack, client, url, root, scenario.targets.values())
        paths = {k: "targets/" + v["target"] + "/preferences" for k, v in scenario.targets.items()}
        before = success(await client.get(paths["alpha"]))
        assert before["writable"] and not before["data"]["pins"]
        body = dict(
            connectionEpoch=before["epoch"],
            scope=before["scope"],
            revision=before["revision"],
            data=dict(before["data"], pins=[ACTIVE]),
        )
        saved = success(await client.patch(paths["alpha"], json=body))
        assert saved["data"]["pins"] == [ACTIVE]
        mode = "rust" if binary else "python"
        await probe(mode, port, root / "tls.crt", password, "fe11_selection_pair.mjs", narrow=narrow)
        for host in hosts:
            current = success(await client.get(paths[host.account]))
            assert current["data"]["pins"] == ([ACTIVE] if host.account == "alpha" else [])
            assert current["epoch"] == scenario.targets[host.account]["epoch"]
            host.verify_scope(mode, extra_reads=("thread/unsubscribe",))
            assert host.calls("thread/resume")
            assert {p["threadId"] for p in host.calls("thread/turns/list")} == {ACTIVE}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe11-select-") as folder:
        asyncio.run(run(Path(folder), binary, args.narrow))
