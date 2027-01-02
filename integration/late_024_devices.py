"""024 INT-100. Two independent devices wait for the same native read when an admin disables the user."""

import asyncio
import json
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory


async def verify(target, peer, admin, user):
    from quota_service_023_probe import LIMITS, USERS, blocked, success
    from websockets.exceptions import ConnectionClosed

    clients = [target.client, peer]
    host, path = target.host, target.base + "/limits"
    before = [success(await c.get("auth/session")) for c in clients]
    assert all(r["authenticated"] and r["user"]["id"] == user for r in before)
    assert len({r["deviceId"] for r in before}) == 2 and not host.calls(LIMITS)
    assert before[0]["workspace"]["id"] == before[1]["workspace"]["id"]
    sent = asyncio.Event()

    async def trace(name, _):
        if name == "http11.send_request_headers.complete":
            sent.set()

    async with host.hold(LIMITS, [clients[0].get(path)]) as tasks:
        second = asyncio.create_task(peer.get(path, extensions={"trace": trace}))
        await asyncio.wait_for(sent.wait(), 2)
        # The 023 same-owner control observes one full second of overlap.
        done, _ = await asyncio.wait([tasks[0], second], timeout=1, return_when=asyncio.FIRST_COMPLETED)
        assert not done and len(host.calls(LIMITS)) == len(host.held) == 1
        ws, frame = host.held.pop()
        disabled = success(await admin.patch(USERS + "/" + user, json={"enabled": False}))
        assert disabled["enabled"] is False
        try:
            await ws.send(frame)
        except ConnectionClosed:
            pass
    late = [tasks[0].result(), await second]
    again = [await c.get(path) for c in clients]
    for response in late + again:
        assert response.status_code == 401 and blocked(response) and "x-rc-stub" not in response.headers
        assert response.json()["code"] == "AUTH_REQUIRED" and response.json()["requestId"]
    after = [success(await c.get("auth/session")) for c in clients]
    assert all(
        r["authenticated"] is False and not r.keys() & {"user", "workspace", "deviceId"} for r in after
    )
    assert success(await admin.get("auth/session"))["authenticated"]
    assert len(host.calls(LIMITS)) == 1 and not host.responses and not host.unexpected
    assert not any(
        host.calls(k) for k in ("turn/start", "turn/steer", "thread/resume", "thread/settings/update")
    )
    print(
        "DEVICES",
        json.dumps(
            dict(
                devices=len(before),
                inFlight=[r.status_code for r in late],
                after=[r.status_code for r in again],
                authenticated=[r["authenticated"] for r in after],
                native=len(host.calls(LIMITS)),
                writes=0,
            )
        ),
        flush=True,
    )


def inside(group):
    import quota_service_023_probe as probe

    assert __debug__ and group in ("A", "B") and (Path("/rc") / group).is_file()
    assert {n for _, n in socket.if_nameindex()} == {"lo"}
    probe.verify = verify
    with TemporaryDirectory() as tmp, probe.private_environment(Path(tmp)):
        asyncio.run(probe.run(Path(tmp), group))
    probe.finish()


def outside():
    import argparse
    from concurrent.futures import ThreadPoolExecutor
    import re
    import shutil
    from ab024_services import lab, stage
    from batch import require
    from candidate_controls import bound
    from late_024 import setup
    from scripts.build.common import digest

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--read", action="store_true")
    a = cli.parse_args()
    root = a.output.absolute()
    pins, groups = setup(a.matrix.resolve(strict=True), root)
    script = Path(__file__)
    if not a.read:
        root.mkdir()

    def task(g):
        folder = root / g
        src = folder / "src"
        program = groups[g][0] / "backend/codex-rc"
        proof = groups[g][1]
        if not a.read:
            folder.mkdir()
            stage(src, pins, g)
            shutil.copyfile(script, src / script.name)
            launch = bound(lab.sandbox, PROBE=script.name, parse=lambda _, rc, raw: rc)
            code = launch(src, folder, g, program)
            (folder / "exit").write_text(str(code))
        with TemporaryDirectory(dir=root) as temp:
            expected = stage(Path(temp), pins, g)
        require(all(digest(src / k) == v for k, v in expected.items()), "Changed fixtures")
        require(
            digest(script) == digest(src / script.name) and digest(program) == proof["binarySha256"],
            "Changed device probe or program",
        )
        out = folder / (g + ".out")
        require(
            (folder / "exit").read_text() == "0" and not (folder / (g + ".err")).read_bytes(),
            "Check device logs",
        )
        lines = out.read_text().splitlines()
        require(
            len(lines) == 5
            and lines[0] == "Codex RC configuration is valid."
            and re.fullmatch("HTTPS certificate SHA-256: [a-f0-9]{64}", lines[1])
            and lines[2].startswith("DEVICES ")
            and lines[3] == "INT packaged"
            and lines[4] == "PASS: 7 v2 HTTP operations validated against the reference route models",
            "Incomplete device results",
        )
        data = json.loads(lines[2][8:])
        require(
            data
            == dict(
                devices=2,
                inFlight=[401, 401],
                after=[401, 401],
                authenticated=[False, False],
                native=1,
                writes=0,
            ),
            "Wrong disable response",
        )
        print(g, digest(out), data)
        return dict(group=g, proof=proof, log=digest(out), observed=data)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = dict(pins=pins, script=digest(script), rows=list(pool.map(task, "AB")))
    path = root / "results.json"
    if a.read:
        require(json.loads(path.read_bytes()) == results, "Changed device results")
    else:
        with path.open("x") as f:
            json.dump(results, f, indent=2, sort_keys=True)
    print(digest(path))


if __name__ == "__main__":
    if Path.cwd() == Path("/lab"):
        inside(sys.argv[1])
    else:
        outside()
