"""Only restart_018.py may run this fixed service in a fresh network and file namespace."""

import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import connection_pair
import enrollment_pair
from fe11_retention_pair import Retention
from rollback_probe import BINARIES, configuration_environment, profile, service, _prepare_instance
from runtime_pair import probe
from rust_cli import free_port, start
from rust_fixture import ENROLL, login, success
import ssh_fixture
import ssh_concurrency_pair
import ssh_forms_pair
import ssh_settings_pair


def counts(**values):
    print("NATIVE", json.dumps(values, separators=(",", ":")), flush=True)


@asynccontextmanager
async def instance(home, group):
    port = free_port()
    assert port > 1024 and port not in (6202, 7002, 8001)
    root = home / "state"
    config = profile(home, "state", port)
    binary = BINARIES[group]
    url = f"https://127.0.0.1:{port}"
    async with AsyncExitStack() as managed:
        if group in "AB":
            root.mkdir(mode=0o700)
            bootstrap = []
            with configuration_environment(config):
                _prepare_instance(root, True, initial_password=bootstrap.append)
            await managed.enter_async_context(service(binary, config))
            initial = bootstrap.pop()
        else:
            initial = managed.enter_context(start(binary, config))
        assert initial
        password = secrets.token_urlsafe(24)
        async with login(url, root, initial) as owner:
            assert success(await owner.get("auth/session"))["mustChangePassword"]
            assert (
                await owner.post("auth/password", json=dict(currentPassword=initial, newPassword=password))
            ).status_code == 200

        async def restart():
            await managed.aclose()
            await managed.enter_async_context(service(binary, config))

        yield port, root, password, restart


async def management(home, group, case, touch):
    @asynccontextmanager
    async def bound(folder, pin, binary):
        assert folder == home and pin == home / "known_hosts" and pin.is_file() and binary is None
        async with instance(home, group) as (port, root, password, _):
            yield port, root, password

    assert group in "AB"
    if case in ("details", "enroll"):

        class Target(ssh_fixture.Target):
            def __init__(self, *args):
                super().__init__(*args)
                observed.append(self)

        observed = []
        driver = connection_pair if case == "details" else enrollment_pair
        with patch.object(driver, "server", bound), patch.object(driver, "Target", Target):
            if case == "details":
                await driver.run(home, None, touch)
            else:
                assert await driver.run(home, None, touch, "ready")
        (host,) = observed
        ssh_fixture.verify_host(host)
        counts(verified=1, auth=len(host.auth), targets=1)
        return
    with patch.object(ssh_fixture, "server", bound):
        if case in ("concurrent", "settings"):
            script, verify, setup = (
                ("ssh_concurrency_pair.mjs", ssh_concurrency_pair.verify, None)
                if case == "concurrent"
                else ("ssh_settings_pair.mjs", ssh_settings_pair.verify, ssh_settings_pair.offline)
            )
            await ssh_fixture.run(
                home, None, script, ("paired",), True, verify, {}, ssh_fixture.Target, setup
            )
            counts(verified=1, targets=int(case == "concurrent"))
            return
        assert case == "forms"
        await ssh_fixture.run(
            home,
            None,
            "ssh_forms_pair.mjs",
            ("typed", "temporary", "saved"),
            True,
            ssh_forms_pair.verify,
            dict(password="typed", key="temporary"),
            ssh_fixture.Target,
            ssh_forms_pair.offline,
        )
    counts(verified=1, targets=3)


class Reboot(Retention):
    sequence = ("confirmed", "restart")

    async def advance(self, step):
        if step == "confirmed":
            return await super().advance(step)
        assert step == "restart" and len(self.auth) == 1
        self.after = len(self.frames)
        self.running = False
        self.loaded.clear()
        await self.restart()
        self.restarted = True


async def work_plan(home, group, touch):
    async with Reboot(home / "alpha").listen() as host:
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        async with instance(home, group) as (port, root, password, restart):
            url = f"https://127.0.0.1:{port}"
            async with login(url, root, password) as actor:
                record = success(await actor.post(ENROLL, json={**host.enrollment(), "label": host.account}))
                assert record["state"] == "online" and record["connectionEpoch"]
                host.restart = restart
                host.restarted = False
                ok = False
                try:
                    await probe(
                        "python" if group in "AB" else "rust",
                        port,
                        root / "tls.crt",
                        password,
                        "restart_018_pair.mjs",
                        narrow=touch,
                    )
                    status = success(await actor.get("targets/" + record["targetId"] + "/status"))
                    assert (
                        status["state"] == "online"
                        and status["connectionEpoch"]
                        and status["connectionEpoch"] != record["connectionEpoch"]
                    )
                    host.verify_reads()
                    ssh_fixture.verify_host(host)
                    assert host.restarted and len(host.auth) == 2 and not host.loaded
                    assert (
                        not host.responses
                        and not host.calls("turn/start")
                        and not host.calls("thread/goal/get")
                    )
                    assert not any(f.get("method") == "thread/resume" for f in host.frames[host.after :])
                    ok = True
                finally:
                    counts(
                        auth=len(host.auth),
                        verified=int(ok),
                        restart=int(host.restarted),
                        epochs=2 if ok else 0,
                        resumes=len(host.calls("thread/resume")),
                        resumeAfter=sum(
                            f.get("method") == "thread/resume"
                            for f in host.frames[getattr(host, "after", len(host.frames)) :]
                        ),
                        start=len(host.calls("turn/start")),
                        reply=len(host.responses),
                    )


if __name__ == "__main__":
    group, case, view = sys.argv[1:]
    if not (
        __debug__
        and Path.cwd() == Path("/lab")
        and Path.home() == Path("/r/home")
        and group in BINARIES
        and BINARIES[group].is_file()
    ):
        raise SystemExit("Use restart_018.py")
    os.umask(0o077)
    with TemporaryDirectory(dir="/r") as tmp:
        if case == "restart":
            asyncio.run(work_plan(Path(tmp), group, view == "touch"))
        else:
            asyncio.run(management(Path(tmp), group, case, view == "touch"))
