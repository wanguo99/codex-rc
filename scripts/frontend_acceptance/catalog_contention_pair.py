"""Temporary personal-store lock and a changed synthetic account, never a real database."""

import argparse
import asyncio
from contextlib import AsyncExitStack, closing, contextmanager
from pathlib import Path
import sqlite3
import tempfile
from time import monotonic
from unittest.mock import patch

from codex_rc.server import preferences, session_order
from codex_rc.server.personal import personal_busy, personal_db
from fastapi import HTTPException
from plan_target import PlanTarget, READS
from runtime_pair import probe
from runtime_pair_targets import LABELS, Scenario, Target, server
from rust_fixture import ACTIVE, SAVED, login


class ScenarioTarget(PlanTarget):
    sequence = ("start", "finished", "change", "done")

    def __init__(self, home, label, gate):
        super().__init__(home)
        self.title = self.account = label
        self.running = False
        self.gate = gate
        if gate.rust and not gate.pin:
            self.sequence = self.sequence[:2]

    def listen(self):
        return super().listen() if self.account == "alpha" else Target.listen(self)

    async def advance(self, step):
        self.gate.advance(step)

    async def rpc(self, ws, method, params):
        g = self.gate
        if method == "thread/list" and params.get("useStateDbOnly"):
            ids = set(params.get("includedThreadIds", ()))
            if ids == {SAVED} and g.pin:
                g.members.append((self, params["archived"]))
                if params["archived"]:
                    return {"data": []}
            if ids == {ACTIVE, SAVED} and not g.pin:
                g.members.append((self, params["archived"]))
                if g.step == "change" and len(g.members) == 2:
                    # The second catalogue read invalidates the first account.
                    g.changed = g.members[0][0]
        result = await super().rpc(ws, method, params)
        if method == "account/read":
            if g.changed is self:
                g.changed_reads += 1
                return {**result, "userId": "changed-synthetic-account"}
            if g.step == "start":
                g.identities.append((self, len(g.attempts)))
        return result

    def verify(self):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert all(p["threadId"] == ACTIVE for p in self.calls("thread/resume"))
        assert all(p["currentAccountOnly"] for p in self.calls("thread/list"))
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert not self.responses and not self.unexpected
        assert {f.get("method") for f in self.frames} <= READS


class Gate:
    def __init__(self, pin, rust):
        self.pin, self.rust = pin, rust
        self.step = self.changed = self.lock = None
        self.members, self.identities, self.attempts = [], [], []
        self.changed_reads = 0

    @contextmanager
    def observe(self, database, *, timeout=1):
        # Only observe the in-process Python service. Let the real SQLite
        # exception escape so that the service owns all retry decisions.
        if timeout != 0 or self.step not in {"start", "change"}:
            with personal_db(database, timeout=timeout) as db:
                yield db
            return
        assert database == self.db
        self.attempts.append(monotonic())
        try:
            with personal_db(database, timeout=0) as db:
                yield db
        except HTTPException as exc:
            assert personal_busy(exc) and self.lock.in_transaction
            if self.step == "change":
                self.changed = self.beta
                self.lock.rollback()
            elif len(self.attempts) == 2:
                self.lock.rollback()
            raise

    def snapshot(self):
        return self.repo.execute(
            "SELECT target_id,account_scope,revision,data FROM central_preferences ORDER BY target_id"
        ).fetchall()

    def advance(self, step):
        self.step = step
        if step in ("start", "change"):
            self.attempts.clear()
            self.members.clear()
            if step == "start" or self.pin:
                self.lock.execute("BEGIN EXCLUSIVE")
            # Rust's write does not pass through the Python storage observer.
            # Make this a stale-account check only, not a simulated retry.
            if self.pin and step == "change" and self.rust:
                self.changed = self.beta
            return
        if self.rust:
            if self.pin or step == "finished":
                assert self.lock.in_transaction
            self.lock.rollback()
            assert not self.attempts and not self.members
        elif step == "finished":
            first, second, third = self.attempts
            assert second - first >= 0.049 and third - second >= 0.199
            for host in [self.alpha] if self.pin else [self.alpha, self.beta]:
                assert {(host, 1), (host, 2)} <= set(self.identities)
            assert not self.lock.in_transaction
        if not self.rust:
            if self.pin:
                host = self.alpha if step == "finished" else self.beta
                assert self.members == [(host, False), (host, True)]
            else:
                assert len(self.members) == 2 and set(self.members) == {
                    (self.alpha, False),
                    (self.beta, False),
                }
        if step == "finished":
            self.before = self.snapshot()
            assert [r[2] for r in self.before] == ([1] if self.pin else ([] if self.rust else [1, 1]))
        else:
            assert self.snapshot() == self.before and not self.lock.in_transaction
            if self.pin or not self.rust:
                assert self.changed is not None and self.changed_reads
                assert len(self.attempts) == int(self.pin and not self.rust)


async def run(home, binary, narrow):
    g = Gate(narrow, bool(binary))
    async with AsyncExitStack() as stack:
        hosts = [
            await stack.enter_async_context(ScenarioTarget(home / label, label, g).listen())
            for label in LABELS
        ]
        g.alpha, g.beta = hosts
        pin = home / "known_hosts"
        pin.write_bytes(b"".join((h.root / "known_hosts").read_bytes() for h in hosts))
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        client = await stack.enter_async_context(login(f"https://127.0.0.1:{port}", root, password))
        await Scenario(client, hosts).enroll()
        g.db = root / ("central.sqlite3" if binary else "private.sqlite3")
        if not binary:
            with personal_db(g.db):
                pass
            stack.enter_context(
                patch.object(preferences if narrow else session_order, "personal_db", g.observe)
            )
        for key, path, mode in (
            ("repo", g.db, "ro"),
            ("lock", g.db.with_suffix(".sqlite3.personal.sqlite3"), "rw"),
        ):
            assert path.resolve(strict=True).is_relative_to(home.resolve())
            db = stack.enter_context(
                closing(
                    sqlite3.connect(
                        path.resolve().as_uri() + "?mode=" + mode, uri=True, timeout=2 if key == "repo" else 0
                    )
                )
            )
            setattr(g, key, db)
        assert not g.snapshot()
        await probe(
            "rust" if binary else "python",
            port,
            root / "tls.crt",
            password,
            "catalog_contention_pair.mjs",
            narrow=narrow,
        )
        assert tuple(g.alpha.observed) == g.alpha.sequence and g.step == g.alpha.sequence[-1]
        assert g.snapshot() == g.before
        for host in hosts:
            host.verify()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with tempfile.TemporaryDirectory(prefix="fe4-lock-") as folder:
        asyncio.run(run(Path(folder), binary, args.narrow))
