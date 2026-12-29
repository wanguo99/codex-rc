"""Compare the live HTTPS server with the selected published Web inputs."""

import hashlib
import json


def verify_public(client, receipt):
    """Hash actual response bytes without letting HTTPX decompress the body."""
    import re

    report = json.loads(receipt.read_bytes())
    files = report["files"]
    tree = hashlib.sha256()
    for name, expected in sorted(files.items()):
        tree.update(name.encode() + b"\0" + bytes.fromhex(expected))
    if tree.hexdigest() != report["sha256"]:
        raise RuntimeError("Web manifest digest mismatch")
    if not {"index.html", "sw.js"} <= files.keys() or not all(
        any(name.startswith("assets/") and name.endswith(suffix) for name in files)
        for suffix in (".js", ".css")
    ):
        raise RuntimeError("Incomplete Web manifest")
    count = 0
    for name, expected in sorted(files.items()):
        if name == "portable-release.json":
            if client.get("/portable-release.json").status_code != 404:
                raise RuntimeError("Release metadata is public")
            continue
        if name not in {"index.html", "sw.js", "manifest.webmanifest"} and not re.fullmatch(
            r"(?:assets|icons)/[\w.-]+", name
        ):
            raise RuntimeError("Unexpected public asset path")
        coding = "gzip" if name.endswith(".gz") else "br" if name.endswith(".br") else None
        path = name[:-3] if coding else name
        if path not in files:
            raise RuntimeError(f"Orphan encoded asset: {name}")
        url = "/" if name == "index.html" else "/" + path
        with client.stream("GET", url, headers={"Accept-Encoding": coding or "identity"}) as response:
            if response.status_code != 200 or response.headers.get("content-encoding") != coding:
                raise RuntimeError(f"Unexpected HTTPS status or encoding: {name}")
            actual = hashlib.sha256()
            for chunk in response.iter_raw():
                actual.update(chunk)
            if actual.hexdigest() != expected:
                raise RuntimeError(f"Unexpected HTTPS bytes: {name}")
        count += 1
    print(f"PASS {count} HTTPS responses including negotiated gzip and br")


def rust_http():
    import ssl
    import tempfile
    from pathlib import Path

    import httpx
    from rust_cli import free_port, start

    with tempfile.TemporaryDirectory() as tmp:
        port = free_port()
        profile = Path(tmp) / "rc.toml"
        profile.write_text(f"port={port}\nconfig_dir='isolated'\n")
        with start(Path("/work/service"), profile):
            tls = ssl.create_default_context(cafile=str(Path(tmp) / "isolated/tls.crt"))
            with httpx.Client(
                base_url=f"https://127.0.0.1:{port}", verify=tls, trust_env=False, timeout=15
            ) as client:
                verify_public(client, Path("/work/assets-manifest.json"))


async def paired_service(executable):
    """Exercise one shared Thread with two authenticated Web clients and a synthetic SSH host."""
    import asyncio
    from pathlib import Path
    import tempfile

    from rust_cli import auth_check, free_port, start
    from rust_fixture import (
        ACTIVE,
        ENROLL,
        PIN_SETTING,
        SOCKET,
        TURN,
        Fixture,
        eventually,
        login,
        success,
        workbench,
    )

    class PairedFixture(Fixture):
        primary = None
        history = None

        async def rpc(self, ws, method, params):
            if method == "initialize":
                if self.primary is None:
                    self.primary = ws
                    assert params["capabilities"] == {"experimentalApi": True, "requiredHumanApproval": True}
                else:
                    assert params["capabilities"] == {"experimentalApi": True}
                    self.history = ws
                    return {"userAgent": "synthetic/history"}
            if ws is not self.primary:
                assert method in {"account/read", "thread/turns/list", "thread/items/list", "thread/read"}
            return await super().rpc(ws, method, params)

    async def event(ws, kind):
        async with asyncio.timeout(10):
            async for payload in ws:
                frame = json.loads(payload)
                if frame["type"] == kind:
                    return frame
        raise AssertionError("WSS closed before " + kind)

    with tempfile.TemporaryDirectory() as tmp:
        parent = Path(tmp)
        port = free_port()
        url = f"https://127.0.0.1:{port}"
        profile = parent / "rc.toml"
        profile.write_text(
            f"port={port}\nconfig_dir='isolated'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n"
        )
        root = parent / "isolated"
        async with PairedFixture(parent).listen() as host:
            with start(executable, profile) as initial:
                password = auth_check(url, root, initial)
                async with login(url, root, password) as first, login(url, root, password) as peer:
                    host.write_pin(False)
                    denied = await first.post(ENROLL, json=host.enrollment())
                    # The enrollment endpoint maps a host pin conflict to HTTP_409.
                    assert denied.status_code == 409 and denied.json()["code"] == "HTTP_409" and not host.auth
                    assert success(await first.get("targets"))["items"] == []
                    host.write_pin()
                    value = success(await first.post(ENROLL, json=host.enrollment()))
                    assert value["state"] == "online" and host.paths and set(host.paths) == {SOCKET}, (
                        value["state"],
                        len(host.paths),
                        host.unexpected,
                    )
                    assert host.commands[0] == "/usr/bin/id -u"
                    tid = value["targetId"]
                    path = f"targets/{tid}/threads/{ACTIVE}/interactions"
                    epoch = value["connectionEpoch"]
                    clients = (first, peer)
                    async with (
                        workbench(first, url, root, first.headers["X-RC-Device"]) as a,
                        workbench(peer, url, root, peer.headers["X-RC-Device"]) as b,
                    ):
                        for ws in (a, b):
                            state = await event(ws, "targets.changed")
                            assert state["targets"][tid]["epoch"] == epoch
                            await ws.send(
                                json.dumps(
                                    {
                                        "type": "transcript.subscribe",
                                        "subscription": 1,
                                        "scope": {"target": tid, "epoch": epoch, "threadId": ACTIVE},
                                    }
                                )
                            )
                            view = await event(ws, "transcript.live")
                            assert view["reset"] and view["turns"][0]["items"][0]["text"] == "Fixture reply"
                        await host.emit(
                            "item/agentMessage/delta", turnId=TURN, itemId="answer", delta=" appended"
                        )
                        for ws in (a, b):
                            change = await event(ws, "transcript.live")
                            assert (
                                not change["reset"] and change["turns"][0]["items"][0]["delta"] == " appended"
                            )
                        for client in clients:
                            pending = success(await client.get(path))["pending"]
                            assert len(pending) == 1 and pending[0]["command"] == "pwd"
                        await host.resolve()

                        async def resolved():
                            for client in clients:
                                if success(await client.get(path))["pending"]:
                                    return False
                            return True

                        await eventually(resolved)
                    assert not host.responses and not host.unexpected
                    assert host.primary is not None and host.history is not None
                    assert [p["threadId"] for p in host.calls("thread/resume")] == [ACTIVE]
    print(
        "PASS SSH pin rejection before authentication, two WSS clients, active Thread, live delta and remote approval resolution"
    )


if __name__ == "__main__":
    import asyncio
    from pathlib import Path

    rust_http()
    asyncio.run(paired_service(Path("/work/service")))
