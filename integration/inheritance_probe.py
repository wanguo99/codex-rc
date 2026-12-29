"""Private HTTPS migration exercises for inheritance_lab.py. Never accepts a server address."""

import asyncio
from contextlib import asynccontextmanager, closing
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
import traceback
from types import SimpleNamespace

from rollback_probe import (
    BINARIES,
    certificate,
    configuration_environment,
    _prepare_instance,
    offline,
    profile,
    reconnect,
    service,
)
from rust_cli import free_port
from rust_contract import finish
from rust_fixture import ENROLL, eventually, login, success
from test_rust_admission import Target
from test_rust_plan_history import Fixture, PlanViews, TURN
from test_rust_python_import import DB, PERSONAL, PENDING, operation, untouched
from codex_rc.server.repository import StateRepository


class StateHost(Fixture):
    # Goal data belongs to the native service. A different value after a cutover
    # lets us distinguish it from a cached or migrated historical plan.
    generation = 0

    async def rpc(self, ws, method, p):
        if method == "thread/goal/get":
            assert p == dict(threadId=self.threads[0])
            return dict(
                goal=dict(
                    threadId=self.threads[0],
                    objective=f"fixture-{self.generation}",
                    status="paused",
                    createdAt=1,
                    updatedAt=self.generation,
                    tokensUsed=0,
                    timeUsedSeconds=0,
                )
            )
        return await super().rpc(ws, method, p)


def snapshot(root, expected):
    # All connections are closed before this call. Only metadata and counts
    # are read, with neither migrations nor SQLite side files on the copy.
    tables = {
        DB: [
            "central_operations",
            "central_preferences",
            "central_push_key",
            "central_push_subscriptions",
            "web_sessions",
            "target_grants",
        ],
        PERSONAL: ["reading", "thread_plans"],
    }
    counts = {}
    for name, keys in tables.items():
        path = root / name
        assert path.is_file()
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            for key in keys:
                counts[key] = db.execute(f"SELECT count(*) FROM {key}").fetchone()[0]
            if name == PERSONAL:
                assert db.execute("SELECT thread,confirmed_at FROM thread_plans").fetchall() == [
                    (expected.ident, expected.stamp)
                ]
    return counts


def prefs(view):
    return {key: view[key] for key in ("data", "revision", "manualRanks", "scope")}


def interrupted(source, host, state, saved):
    # The synthetic server is stopped. Populate both supported pending states,
    # scoped to this one synthetic owner and two other threads of the same host.
    repo = StateRepository(source / DB)
    with repo.db() as db:
        actor, account, epoch = db.execute(
            """SELECT actor_device,account_scope,origin_epoch
               FROM central_operations WHERE target_id=? AND operation_id=? AND state='confirmed'""",
            (state.target, saved.operation),
        ).fetchone()
    assert actor in state.devices and epoch in state.epochs and account
    for thread, stage in zip(host.threads[5:7], PENDING, strict=True):
        ident = operation(repo, state.target, actor, stage)
        with repo.db(write=True) as db:
            row = db.execute(
                """UPDATE central_operations SET thread_id=?, account_scope=?, origin_epoch=?
                   WHERE operation_id=? AND target_id=? AND state=?""",
                (thread, account, epoch, ident, state.target, stage),
            )
            assert row.rowcount == 1
        state.pending[ident] = thread
    assert len(state.pending) == 2


async def receipts(target, peer, state, saved):
    for client in (target.client, peer):
        path = target.record(dict(operationId=saved.operation))
        assert success(await client.get(path)) == saved.receipt
        for ident, thread in state.pending.items():
            row = success(await client.get(target.record(dict(operationId=ident))))
            assert (row["targetId"], row["threadId"], row["operationId"]) == (target.id, thread, ident)
            assert (row["state"], row["action"], row["reviewed"]) == ("unknown", "archive", False)
    assert not target.host.calls("thread/archive")


async def cold(t, peer, saved):
    plans = PlanViews(t, peer)
    old = saved.plan if saved else None
    stamp = saved.stamp if saved else None
    for actor in (t.client, peer):
        result = await plans.view(actor)
        assert not result["thread"]["attached"] and not result["thread"]["planRevision"]
        assert result["thread"]["planReportId"] is None and result["planIssue"] is None
        assert result["plan"] is result["planConfirmedAt"] is None
        assert (result["lastPlan"], result["lastPlanConfirmedAt"]) == (old, stamp)
        assert success(await actor.get(t.thread(0) + "/details?section=goal"))["goal"] is None


async def real_plan(t, peer, saved, phase):
    host = t.host
    path = t.thread(0)
    body = t.body()
    response = success(await t.resume(0, body))
    assert response["state"] == "confirmed" and response["action"] == "resume"
    assert success(await peer.get(t.record(body))) == response
    plans = PlanViews(t, peer)
    if saved:
        previous = await plans.view(t.client)
        assert previous["plan"] is None
        assert previous["lastPlan"] == saved.plan and previous["lastPlanConfirmedAt"] == saved.stamp
    goal = success(await peer.get(path + "/details?section=goal"))["goal"]["goal"]
    assert (goal["objective"], goal["updatedAt"], goal["status"]) == (
        f"fixture-{host.generation}",
        host.generation,
        "paused",
    )
    steps = [
        dict(step="fixture-" + phase, status="completed"),
        dict(step="fixture-progress", status="inProgress"),
        dict(step="fixture-next", status="pending"),
    ]
    await host.emit("turn/plan/updated", threadId=host.threads[0], turnId=TURN, plan=steps)
    current = dict(turnId=TURN, steps=steps)
    observed = await plans.verify("observed-" + phase, current)
    stamp = observed["planConfirmedAt"]
    if saved:
        assert current != saved.plan and stamp > saved.stamp
    await host.emit("turn/plan/updated", threadId=host.threads[0], turnId=TURN, plan=[])
    rejected = await plans.verify(
        "ignored-" + phase,
        current,
        issue="没有收到有效的阶段列表。",
    )
    assert rejected["thread"]["planReportId"] != observed["thread"]["planReportId"]
    assert rejected["planConfirmedAt"] == stamp
    return SimpleNamespace(
        ident=host.threads[0], plan=current, stamp=stamp, receipt=response, operation=body["operationId"]
    )


async def updates(t, peer, before, phase):
    a, b, pinned = t.host.threads[:3]
    path = t.base + "/preferences"
    if phase == "source":
        payload = dict(
            data=dict(pins=[pinned], manualOrder=[pinned, a, b], seen={a: "1" * 24, b: None}),
            connectionEpoch=t.epoch,
            scope=before["scope"],
            revision=0,
        )
        before = success(await t.client.patch(path, json=payload))
        assert before["revision"] == 1
    positions = {b: 0, a: 1} if phase == "source" else {a: 0, b: 1}
    row = dict(
        targetId=t.id,
        connectionEpoch=t.epoch,
        revision=before["revision"],
        scope=before["scope"],
        positions=positions,
    )
    order = dict(pinned=False, targets=[row])
    (result,) = success(await t.client.patch("session-order", json=order))
    assert result["revision"] == before["revision"] + 1
    assert result["manualRanks"] == positions
    assert result["data"] == dict(
        pins=[pinned], manualOrder=[pinned, *positions], seen={a: "1" * 24, b: None}
    )
    assert (await peer.patch("session-order", json=order)).status_code == 409
    assert success(await peer.get(path)) == result
    return prefs(result)


async def mark(t, peer, query, old, phase):
    path = t.thread(0) + "/reading"
    offset = dict(source=-13, imported=9, rollback=27)[phase]
    marker = dict(turn=TURN, item="fixture", width=420, offset=offset, pages=1, block=3, fraction=0.3)
    body = dict(revision=old["revision"], mark=marker)
    result = success(await t.client.patch(path, params=query, json=body))
    assert result == dict(revision=old["revision"] + 1, mark=marker)
    assert (await peer.patch(path, params=query, json=body)).status_code == 409
    assert success(await peer.get(path, params=query)) == result
    return result


async def notifications(t, peer, saved, phase):
    # Configuration only. The one synthetic subscription is created at the
    # very end of the source run. No test notification or external send.
    initial = success(await t.client.get("notifications"))
    assert initial == dict(enabled=False, bark=False, publicKey=initial["publicKey"])
    assert success(await peer.get("notifications")) == initial
    if saved:
        assert initial["publicKey"] == saved.notice
    if phase == "source":
        config = dict(barkKey=secrets.token_urlsafe(24))
        assert success(await t.client.put("notifications", json=config)) == dict(initial, bark=True)
        assert success(await t.client.get("notifications")) == dict(initial, bark=True)
        assert success(await peer.get("notifications")) == initial
    return initial["publicKey"]


@asynccontextmanager
async def clients(state, host, folder, program, phase):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    config = profile(folder.parent, folder.name, port)
    host.loaded.clear()
    host.is_rust = program in "CD"
    host.generation += 1
    if phase == "source":
        initial = []
        folder.mkdir(mode=0o700)
        with configuration_environment(config):
            _prepare_instance(folder, True, initial_password=initial.append)
    elif host.is_rust:
        if phase == "imported":
            assert not (folder / "tls.crt").exists()
            certificate(folder)
        with config.open("a") as dest:
            print(f"tls_cert='{folder.name}/tls.crt'\ntls_key='{folder.name}/tls.key'", file=dest)
    async with service(BINARIES[program], config):
        if phase == "source":
            password = initial.pop()
            async with login(url, folder, password) as first:
                change = dict(currentPassword=password, newPassword=state.password)
                assert (await first.post("auth/password", json=change)).status_code == 200
        async with login(url, folder, state.password) as actor:
            if phase == "source":
                provision = success(await actor.post(ENROLL, json=host.enrollment()))
                state.target = provision["targetId"]
            elif phase == "imported":
                # First-login recovery is independently covered by INT-016.
                await reconnect(actor, state.target)

            async def online():
                record = success(await actor.get(f"targets/{state.target}/status"))
                return record if record["state"] == "online" else None

            link = await eventually(online, 10)
            assert link["connectionEpoch"] not in state.epochs
            state.epochs.add(link["connectionEpoch"])
            async with login(url, folder, state.password) as peer:
                for device in (actor, peer):
                    user = success(await device.get("auth/session"))
                    account = tuple(user[k]["id"] for k in ("workspace", "user"))
                    if state.account is None:
                        state.account = account
                    assert account == state.account
                    assert user["deviceId"] not in state.devices
                    state.devices.add(user["deviceId"])
                    items = success(await device.get("targets"))["items"]
                    assert [(v["id"], v["role"]) for v in items] == [(state.target, "owner")]
                yield Target(actor, host, None, link), peer


async def exercise(state, host, folder, program, phase, saved=None, *, read_only=False):
    state.stage = phase
    state.step = "login"
    resumes = len(host.calls("thread/resume"))
    goals = len(host.calls("thread/goal/get"))
    auth = len(host.auth)
    async with clients(state, host, folder, program, phase) as (target, peer):
        state.step = "history"
        await cold(target, peer, saved)
        assert len(host.calls("thread/resume")) == resumes and len(host.calls("thread/goal/get")) == goals
        state.step = "receipts"
        if saved:
            await receipts(target, peer, state, saved)
        state.step = "preferences"
        view = success(await target.client.get(target.base + "/preferences"))
        assert view["writable"] and view["epoch"] == target.epoch
        assert success(await peer.get(target.base + "/preferences")) == view
        assert prefs(view) == saved.prefs if saved else view["revision"] == 0
        state.step = "reading"
        query = dict(scope=view["scope"], epoch=target.epoch)
        old = success(await peer.get(target.thread(0) + "/reading", params=query))
        assert old == (saved.mark if saved else dict(revision=0, mark=None))

        if read_only:
            result = saved
        else:
            state.step = "order"
            ordered = await updates(target, peer, view, phase)
            state.step = "bookmark"
            position = await mark(target, peer, query, old, phase)
            state.step = "replace"
            result = await real_plan(target, peer, saved, phase)
            result.prefs, result.mark = ordered, position
        state.step = "notifications"
        result.notice = await notifications(target, peer, saved, phase)
        state.step = "shutdown"
    state.step = "post"
    expected = int(not read_only)
    assert len(host.calls("thread/resume")) == resumes + expected
    assert len(host.calls("thread/goal/get")) == goals + expected
    assert len(host.auth) == auth + 1
    assert not any(
        host.calls(k)
        for k in ("thread/goal/set", "thread/goal/clear", "turn/start", "turn/steer", "turn/interrupt")
    )
    assert not host.responses and not host.unexpected
    state.steps.append(
        dict(
            phase=phase,
            group=program,
            prior=saved is not None,
            orderBefore=view["revision"],
            orderAfter=result.prefs["revision"],
            readingBefore=old["revision"],
            readingAfter=result.mark["revision"],
            resume=expected,
            goalReads=expected,
            devices=2,
            confirmedSteps=len(result.plan["steps"]),
            confirmedReceipts=int(saved is not None),
            unknownReceipts=len(state.pending),
            manualReconnect=phase == "imported",
        )
    )
    return result


async def run(root, group, state):
    source, imported, backup, restored = (root / k for k in ("source", "imported", "backup", "restored"))
    async with StateHost(root / "native").listen() as host:
        shutil.copyfile(host.root / "known_hosts", root / "known_hosts")
        old = await exercise(state, host, source, "A", "source")
        state.stage, state.step = "offline", "source"
        interrupted(source, host, state, old)
        before = snapshot(source, old)
        assert before == dict(
            central_operations=3,
            central_preferences=1,
            central_push_key=1,
            central_push_subscriptions=1,
            web_sessions=3,
            target_grants=1,
            reading=1,
            thread_plans=1,
        )
        shutil.copytree(source, backup)
        with untouched(source), untouched(backup):
            state.step = "import"
            offline(source, imported, BINARIES[group])
            after = snapshot(imported, old)
            assert after == dict(before, web_sessions=0, central_push_subscriptions=0)
            changed = await exercise(state, host, imported, group, "imported", old)
            await exercise(state, host, imported, group, "restart", changed, read_only=True)
            state.stage, state.step = "offline", "rollback"
            shutil.copytree(backup, restored)
            prior = snapshot(restored, old)
            assert prior == before
            with untouched(imported):
                update = await exercise(state, host, restored, "A", "rollback", old)
                await exercise(state, host, restored, "A", "reopened", update, read_only=True)
            state.step = "finish"
            assert len(state.epochs) == 5 and len(state.devices) == 10 and len(host.auth) == 5
            finish()
    return dict(passed=True, group=group, phases=state.steps, source=before, imported=after, rollback=prior)


if __name__ == "__main__":
    os.umask(0o077)
    assert __debug__ and os.geteuid() and Path.cwd() == Path("/lab")
    assert os.environ["TMPDIR"] == "/r" and Path.home() == Path("/r/home")
    selected = sys.argv[1]
    assert selected in ("C", "D") and all(BINARIES[k].is_file() for k in ("A", selected))
    outcome = SimpleNamespace(
        stage="offline",
        step="setup",
        steps=[],
        password=secrets.token_urlsafe(24),
        devices=set(),
        epochs=set(),
        pending={},
        account=None,
    )
    try:
        with TemporaryDirectory(dir="/r") as private:
            record = asyncio.run(run(Path(private), selected, outcome))
    except Exception as exc:
        positions = [
            frame.lineno
            for frame in traceback.extract_tb(exc.__traceback__)
            if Path(frame.filename).name == "inheritance_probe.py"
        ]
        record = dict(
            passed=False,
            group=selected,
            phases=outcome.steps,
            stage=outcome.stage,
            step=outcome.step,
            line=positions[-1] if positions else 0,
        )
        print("INHERIT", json.dumps(record), flush=True)
        raise
    print("INHERIT", json.dumps(record))
