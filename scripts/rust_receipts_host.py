"""Synthetic SSH peers for the unmodified two-workbench receipt probe."""

from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

import asyncssh

from plan_fixture import native_goal, native_mode, native_settings
from rust_diff import check
from rust_fixture import ACTIVE, CHILD
from test_child_approvals import child_request, spawned
from test_rust_capabilities import HOME
from test_rust_chat_controls import READS
from test_rust_confirmation import ConfirmHost
from test_rust_history_pages import ITEMS, TURNS, page, turn


def approval(number, thread=ACTIVE):
    return child_request(
        thread,
        number=number,
        availableDecisions=["accept", "decline"],
        command="echo isolated-test",
        cwd="/workspace",
    )


class Host(ConfirmHost):
    """One preloaded root per account. Only its control channel gets events."""

    def __init__(self, root, name, scenario):
        super().__init__(root / name)
        self.account = name
        self.loaded = {ACTIVE}
        self.saved = {ACTIVE}
        self.running = self.waiting = False
        self.mode = "default"
        self.active_turn = self.created = self.goal = None
        if name == "alpha" and scenario == "goal-sync":
            self.goal = native_goal(threadId=ACTIVE, objective="Original")
        if name == "alpha" and scenario == "receipts":
            # The native root approval must be bound to an existing, active turn.
            self.active_turn = "fixture-turn"
            self.running = True

    def meta(self, thread):
        if thread == CHILD:
            return spawned(CHILD, ACTIVE, waiting=self.waiting)
        return super().meta(thread) | dict(
            name=self.account if thread == ACTIVE else "New fixture",
            model="fixture",
            reasoningEffort="high",
        )

    async def event(self, method, **fields):
        await self.inject(dict(method=method, params=dict(threadId=ACTIVE, **fields)))

    async def rpc(self, ws, method, params):
        if method == "initialize":
            # Protected queue reads verify both channels belong to the same daemon.
            await super().rpc(ws, method, params)
            return dict(userAgent="fixture/0.180.0", codexHome=HOME)
        if method == "account/rateLimits/read":
            return dict(rateLimits={})
        if method == "model/list":
            return dict(data=[dict(id="fixture", model="fixture", displayName="Fixture", isDefault=True)])
        if method == "collaborationMode/list":
            return dict(data=[dict(mode="default"), dict(mode="plan")])
        if method == "thread/resume":
            if params["threadId"] == CHILD:
                check(self.waiting and params == dict(threadId=CHILD, excludeTurns=True), "child replay")
                await self.inject(approval(43, CHILD))
                return dict(thread=self.meta(CHILD))
            check(params["threadId"] == ACTIVE, "unexpected root attachment")
            self.stream = ws
            return dict(
                thread=self.meta(ACTIVE),
                model="fixture",
                reasoningEffort="high",
                collaborationMode=native_mode(self.mode),
                initialTurnsPage=await self.rpc(ws, TURNS, params),
            )
        if method == TURNS:
            if params["threadId"] == ACTIVE and self.active_turn:
                return dict(data=[dict(turn(self.active_turn), status="inProgress")])
            return dict(data=[turn("old")] if params["threadId"] == ACTIVE else [])
        if method == ITEMS:
            return page(params["turnId"], [dict(id="text", type="agentMessage", text=self.account)])
        if method == "thread/queue/list":
            check(params == dict(threadId=ACTIVE, limit=1), "idle queue check")
            return dict(data=[])
        if method == "thread/goal/get":
            check(params == dict(threadId=ACTIVE), "goal scope")
            return dict(goal=self.goal)
        if method == "thread/goal/set":
            self.goal = dict(self.goal, objective=params["objective"], updatedAt=self.goal["updatedAt"] + 1)
            return dict(goal=self.goal)
        if method == "thread/settings/update":
            self.mode = params["collaborationMode"]["mode"]
            await self.event("thread/settings/updated", threadSettings=native_settings(self.mode))
            return {}
        if method == "turn/start":
            self.running = True
            self.active_turn = str(uuid4())
            # Completed turns with no chat items are omitted from live WSS snapshots.
            echo = dict(
                type="userMessage",
                id=str(uuid4()),
                clientId=params["clientUserMessageId"],
                content=params["input"],
            )
            return dict(turn=dict(id=self.active_turn, status="inProgress", items=[echo]))
        if method == "thread/start":
            self.created = str(uuid4())
            self.loaded.add(self.created)
            return dict(thread=self.meta(self.created))
        return await super().rpc(ws, method, params)

    def writes(self):
        reads = READS | {
            "model/list",
            "thread/resume",
            "thread/goal/get",
            "thread/queue/list",
            "fs/getMetadata",
        }
        return [
            (frame["method"], frame.get("params", {}))
            for frame in self.frames
            if frame.get("method") and frame["method"] not in reads
        ]


@contextmanager
def home_listing(host):
    """Give the chroot a non-root SFTP home and observe real READDIR requests."""
    visits = []
    canonical = asyncssh.SFTPServer.realpath
    listing = asyncssh.SFTPServer.scandir

    def realpath(server, path):
        return canonical(server, host.cwd.encode() if path == b"." else path)

    async def scandir(server, path):
        check(server.map_path(path) == bytes(host.file_root / "workspace"), "SFTP host and path")
        visits.append(path.decode())
        async for item in listing(server, path):
            yield item

    with (
        patch.object(asyncssh.SFTPServer, "realpath", realpath),
        patch.object(asyncssh.SFTPServer, "scandir", scandir),
    ):
        yield visits
