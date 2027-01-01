"""P6-01. Check the unmodified update settings and the real read path with and without grants."""

import asyncio
import json
from pathlib import Path

from rust_diff import check
from rust_fixture import success
from test_rust_roles import create
from test_rust_update_access import policy
from test_rust_workspace_frames import main, profile


async def controls(url, username, password, *, allowed):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_update_browser.mjs")),
        stdin=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(35):
            await proc.communicate(
                json.dumps(dict(url=url, username=username, password=password, allowed=allowed)).encode()
            )
        check(proc.returncode == 0, ("stock browser update settings", username, allowed))
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def exercise(root, binary, dist, port):
    async with profile(root, binary, dist, port) as (admin, password, url, state, _):
        owner = success(await admin.get("auth/session"))["user"]["id"]
        member, other = await create(admin, url, state, "operator")
        grant = policy(state, binary, [owner, member], managed=True)
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(controls(url, "admin", password, allowed=True))
            tasks.create_task(controls(url, "operator", other, allowed=False))
        grant.unlink()
        await controls(url, "admin", password, allowed=False)


if __name__ == "__main__":
    main(__doc__, {"controls": exercise})
