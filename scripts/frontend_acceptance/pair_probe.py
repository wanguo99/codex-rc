"""H114 and H015/H016/E08 on disposable loopback instances only.

PYTHONPATH=backend:tests:scripts .venv/bin/python -B scripts/frontend_acceptance/pair_probe.py
Add --rust-binary PATH to check an isolated Rust build against its known gaps.
"""

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from codex_rc.server.appearance import AppearanceChange
from codex_rc.server.session_order import SessionOrderWrite
from test_sessions import OTHER, T, metadata

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("receipts", HERE.parent / "probe-browser-receipts.py")
receipts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(receipts)


async def observe(origin, password, username, mode, titles, initial):
    """Use stdin/stdout for the credentials and request models, never the report."""
    process = await asyncio.create_subprocess_exec(
        "node",
        HERE / "pair_probe.mjs",
        receipts.FRONTEND,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        data = dict(origin=origin, password=password, username=username, mode=mode, count=len(titles))
        output, _ = await asyncio.wait_for(process.communicate(json.dumps(data).encode()), 150)
        if process.returncode:
            raise AssertionError(f"{mode} failed with {len(titles)} target(s)")
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    report = json.loads(output)
    orders = report.pop("orders")
    assert len(orders) == (5 if report["engine"] == "chromium" else 4)
    for attempt, item in enumerate(orders):
        order = SessionOrderWrite.model_validate(item["body"])
        assert not order.pinned and len(order.targets) == len(titles)
        assert {t.targetId: set(t.positions) for t in order.targets} == {k: set(v) for k, v in titles.items()}
        for target in order.targets:
            view = initial[target.targetId]
            assert view["writable"] and view["epoch"] == target.connectionEpoch
            assert view["scope"] == target.scope
            assert target.revision == view["revision"] + (attempt if mode == "python" else 0)
        positions = {
            pos: titles[t.targetId][thread] for t in order.targets for thread, pos in t.positions.items()
        }
        assert [positions[1], positions[0]] == item["before"]
    settings = AppearanceChange.model_validate(report.pop("appearance"))
    assert {
        "chatButtons",
        "chatSwipeLeft",
        "sessionMenuOrder",
        "sessionMenuActions",
        "planStageOrder",
    } <= settings.settings.model_fields_set
    assert settings.settings.chatSwipeLeft == "menu" and settings.revision == 0
    return dict(report, mode=mode, targets=len(titles))


class PythonPair(receipts.BrowserProbe):
    async def setup_catalog(self, config, origin, owner_hash="hash"):
        # Show the third preference switch only on a synthetic Python server.
        # Opening terminals is outside this probe's permitted browser requests.
        enabled = self.count == 2 and self.mode == "python"
        await super().setup_catalog(replace(config, ssh_terminal_enabled=enabled), origin, owner_hash)

    async def pair(self):
        alpha, beta = self.ids
        titles = {alpha: {T: "alpha"}}
        if self.count == 1:
            self.wires["beta"].deleted.add(T)
            self.wires["alpha"].indexed_created[OTHER] = dict(
                metadata(OTHER, {"type": "notLoaded"}), name="another", cwd=self.wires["alpha"].cwd
            )
            titles[alpha][OTHER] = "another"
        else:
            titles[beta] = {T: "beta"}
        initial = {}
        for target in titles:
            response = await self.a.get(f"/api/v2/targets/{target}/preferences")
            self.assertEqual(response.status_code, 200)
            initial[target] = response.json()
        report = await observe(self.origin, self.secret, "fixture-one", self.mode, titles, initial)
        if self.mode == "python" and self.count == 2:
            self.assertEqual(report["emptyButtons"], {"peer": 2, "fresh": 2, "reset": 3})
            final = (await self.a.get("/api/v2/appearance")).json()
            self.assertEqual(final["revision"], 3)
            self.assertEqual(final["settings"]["chatButtons"], ["plan", "terminal", "planMode"])
        for wire in self.wires.values():
            self.assertFalse(wire.responses)
            self.assertFalse(
                any(
                    m.startswith("turn/")
                    or m in {"thread/start", "thread/delete", "thread/archive", "thread/settings/update"}
                    for m, _ in wire.calls
                )
            )
        with self.app.state.repository.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM central_operations").fetchone()[0], 0)
            saved = db.execute("SELECT target_id,revision,data FROM central_preferences").fetchall()
        if self.mode == "python":
            self.assertEqual({target for target, _, _ in saved}, set(titles))
            for target, revision, body in saved:
                self.assertEqual(revision, len(report["moves"]))
                self.assertEqual(set(json.loads(body)["manualRanks"]), set(titles[target]))
        else:
            self.assertFalse(saved)
        print(json.dumps(report, sort_keys=True), flush=True)


async def rust_pair(binary, count):
    from rust_cli import auth_check, free_port, start
    from rust_fixture import ACTIVE, SAVED, ENROLL, PIN_SETTING, Fixture, login, success

    class OrderFixture(Fixture):
        def __init__(self, root):
            super().__init__(root)
            self.primary = set()
            self.history = set()
            self.bad_channel = False

        async def rpc(self, ws, method, params):
            if method == "initialize":
                caps = params["capabilities"]
                if self.primary and caps == {"experimentalApi": True}:
                    self.history.add(ws)
                    return {"userAgent": "synthetic/1"}
                if caps != {"experimentalApi": True, "requiredHumanApproval": True}:
                    self.bad_channel = True
                    raise AssertionError("Missing primary approval capability")
                self.primary.add(ws)
            elif ws in self.history and method not in {
                "account/read",
                "thread/items/list",
                "thread/items/read",
                "config/read",
                "thread/queue/list",
            }:
                self.bad_channel = True
                raise AssertionError("Non-read on a history connection")
            return await super().rpc(ws, method, params)

        def meta(self, thread):
            return {
                **super().meta(thread),
                "name": self.account + (" first" if thread == ACTIVE else " second"),
            }

    with tempfile.TemporaryDirectory() as tmp:
        async with AsyncExitStack() as stack:
            home = Path(tmp)
            port = free_port()
            origin = f"https://127.0.0.1:{port}"
            root = home / "private"
            cfg = home / "test.toml"
            cfg.write_text(
                f"port={port}\nconfig_dir='private'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n"
            )
            cfg.chmod(0o600)
            fixtures = []
            for label in ("alpha", "beta")[:count]:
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
                password = auth_check(origin, root, initial)
                async with login(origin, root, password) as client:
                    titles = {}
                    for host in fixtures:
                        body = success(
                            await client.post(ENROLL, json={**host.enrollment(), "label": host.account})
                        )
                        assert body["state"] == "online"
                        titles[body["targetId"]] = {t: host.meta(t)["name"] for t in host.saved}

                    async def read():
                        paths = ["appearance", *(f"targets/{t}/preferences" for t in titles)]
                        return [success(await client.get(path)) for path in paths]

                    before = await read()
                    views = dict(zip(titles, before[1:], strict=True))
                    report = await observe(origin, password, "admin", "rust", titles, views)
                    assert before == await read()
                    for host in fixtures:
                        assert host.primary and not host.bad_channel
                        assert not host.responses
                        assert not any(
                            host.calls(m)
                            for m in (
                                "thread/resume",
                                "thread/start",
                                "turn/start",
                                "turn/steer",
                                "turn/interrupt",
                            )
                        )
                    print(json.dumps(report, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--frontend", type=Path, help="Python only: frontend directory containing dist/")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions must be enabled")
    if args.rust_binary:
        if args.frontend:
            parser.error("Rust uses its embedded assets")
        for count in (1, 2):
            asyncio.run(rust_pair(args.rust_binary.resolve(strict=True), count))
        return
    if args.frontend:
        receipts.FRONTEND = args.frontend.resolve(strict=True)
    tests = unittest.TestSuite()
    for mode in ("python", "simulated-rust"):
        for count in (1, 2):
            case = PythonPair("pair")
            case.mode, case.count = mode, count
            tests.addTest(case)
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(tests).wasSuccessful())


if __name__ == "__main__":
    main()
