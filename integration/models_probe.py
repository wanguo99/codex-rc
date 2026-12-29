"""Compare F19-007 on a device and on an archived thread, exclusively in the private lab."""

import asyncio
from contextlib import asynccontextmanager, redirect_stdout
import io
import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory

from rollback_probe import BINARIES, configuration_environment, _prepare_instance, profile, service
from rust_cli import free_port
from rust_contract import finish
from rust_diff import start_rust
from rust_fixture import ENROLL, login, success
from test_rust_accounts import rotate
from test_rust_admission import Target
from test_rust_models import Models, UPDATE
from test_rust_roles import create


class EdgeModels(Models):
    async def rpc(self, ws, method, params):
        if method != "model/list":
            return await super().rpc(ws, method, params)
        assert params["limit"] == 100 and params["includeHidden"] is False
        if self.variant == "cycle":
            return dict(data=[], nextCursor="same")
        result = await super().rpc(ws, method, params)
        if not params.get("cursor"):
            result["data"].extend([dict(displayName="missing"), dict(model=None)])
            if self.variant == "empty":
                result["data"].append(dict(model=""))
        return result


@asynccontextmanager
async def fresh(group, root, port):
    if group in "CD":
        with start_rust(root, port, BINARIES[group]) as (initial, cert, _):
            yield initial, cert.parent
        return
    state = root / "state"
    state.mkdir(mode=0o700)
    config = profile(root, "state", port)
    values = []
    with configuration_environment(config):
        _prepare_instance(state, True, initial_password=values.append)
    async with service(BINARIES[group], config):
        yield values.pop(), state


async def read(client, host, variant):
    link = success(await client.post(ENROLL, json=host.enrollment(False)))
    target = Target(client, host, None, link)
    host.saved.remove(host.threads[-1])
    assert target.epoch and not host.calls("model/list")
    results = {}
    for code, path, scope, provider in (
        ("H065", target.base, dict(epoch=target.epoch), None),
        ("H097", target.thread(-1), dict(archived=True), "local"),
    ):
        offset = len(host.calls("model/list"))
        response = await client.get(path + "/models", params=scope)
        calls = host.calls("model/list")[offset:]
        cursors = [p.get("cursor") for p in calls]
        assert cursors == [None, "same" if variant == "cycle" else "next"]
        assert all(p.get("modelProvider") == provider for p in calls)
        row = dict(status=response.status_code, native=len(calls))
        if variant == "cycle":
            assert response.status_code == 409
        else:
            body = success(response)
            assert body["available"] and body["provider"] == provider and "secret" not in str(body)
            names = [r["model"] for r in body["items"]]
            assert [n for n in names if n] == ["fixture", "model-default"]
            row.update(items=len(names), empty=names.count(""))
        results[code] = row
    assert not host.loaded and not host.calls("thread/read")
    assert not host.calls("thread/start") and not host.calls(UPDATE)
    return results


async def run(group, variant, root):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with EdgeModels(root).listen() as host:
        host.variant = variant
        async with fresh(group, root, port) as (initial, tls):
            async with login(url, tls, initial) as admin:
                await rotate(admin, initial, secrets.token_urlsafe(24))
                _, secret = await create(admin, url, tls, "worker")
                async with login(url, tls, secret, "worker") as client:
                    result = await read(client, host, variant)
    finish()
    return dict(group=group, variant=variant, models=result)


if __name__ == "__main__":
    if not (
        __debug__
        and Path.cwd() == Path("/lab")
        and Path.home() == Path("/r/home")
        and sys.argv[1] in BINARIES
        and sys.argv[2] in ("normal", "empty", "cycle")
        and BINARIES[sys.argv[1]].is_file()
    ):
        raise SystemExit("Use models_lab.py")
    os.umask(0o077)
    with TemporaryDirectory(dir="/r") as work, redirect_stdout(io.StringIO()):
        record = asyncio.run(run(sys.argv[1], sys.argv[2], Path(work)))
    print(json.dumps(record))
