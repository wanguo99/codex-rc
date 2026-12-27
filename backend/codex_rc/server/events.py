"""Device-bound Codex RC event streams and shared owner/workspace version feeds."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from time import monotonic

from anyio import move_on_after
from fastapi import HTTPException, WebSocket, WebSocketDisconnect

from ..domain import Conflict
from ..events import (
    EVENT_PATH,
    MutesChanged,
    ServiceUpdating,
    WorkbenchPing,
    WorkbenchVisibility,
    client_message,
)
from ..monitor import EventHealth, EVENT_STALL_SECONDS, RUNTIME_COUNTERS
from .live_transcript import (
    TranscriptStream,
    activity_projection,
    attached_thread,
    live_patch,
    live_projection,
)
from .web_identity import WebIdentity


async def _notify_update(ws: WebSocket):
    # Some WebKit clients report a 1012 close as an abnormal network loss.
    # Deliver the explicit signal in order before closing the transport.
    await ws.send_json(ServiceUpdating(type="service.updating", schemaVersion=2).model_dump())
    await ws.close(code=1012)


class OwnerEvents:
    """Coalesce native version changes once per active owner and workspace."""

    def __init__(self, connections, owner):
        self.connections = connections
        self.owner = (owner.user_id, owner.workspace_id)
        self.listeners = set()
        self.ready = asyncio.Event()
        self.changed = asyncio.Queue(maxsize=1)
        self.versions = {}
        self.appearance_revision = 0
        self.workbenches = {}
        self.last_tick = monotonic()
        self.task = asyncio.create_task(self.run())

    def wake(self, *_):
        if self.changed.empty():
            self.changed.put_nowait(None)

    def subscribed(self):
        return any(valid() for valid in self.workbenches.values())

    async def reconcile_scans(self, scans, entries):
        # Passive version feeds never enable discovery, even if another tab
        # previously opened an authenticated workbench for the same account.
        wanted = (
            {entry.target: entry for entry in entries if not entry.manager.scan_health.degraded}
            if self.workbenches
            else {}
        )
        for target, (entry, task) in list(scans.items()):
            if wanted.get(target) is entry and not task.done():
                continue
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            if entry.scan_task is task:
                entry.scan_task = None
            del scans[target]
            if wanted.get(target) is entry and (task.cancelled() or task.exception() is not None):
                entry.manager.scan_failed("task_exited")
        for target, entry in wanted.items():
            if target in scans or entry.scan_task is not None or not self.subscribed():
                continue
            try:
                self.connections.permitted(entry)
            except (PermissionError, KeyError):
                continue
            task = entry.scan_task = asyncio.create_task(
                self.connections.supervise_scans(entry, self.subscribed)
            )
            scans[target] = entry, task
            task.add_done_callback(self.wake)

    async def run(self):
        subscribed = set()
        scans = {}
        try:
            while True:
                entries = [
                    entry
                    for entry in self.connections.active.values()
                    if (entry.owner.user_id, entry.owner.workspace_id) == self.owner
                    and entry.online
                    and entry.manager.synchronized
                    and not entry.rpc.closed.is_set()
                    and entry.task
                    and not entry.task.done()
                    and not entry.task.cancelling()
                ]
                managers = {entry.manager for entry in entries}
                await self.reconcile_scans(scans, entries)
                for m in subscribed - managers:
                    m.watchers.discard(self.changed)
                for m in managers - subscribed:
                    m.watchers.add(self.changed)
                subscribed = managers
                self.versions = {
                    entry.target: {
                        "epoch": entry.manager.epoch,
                        "revision": entry.manager.last_control_seq,
                        "catalogRevision": entry.manager.catalog_revision,
                        "preferencesRevision": entry.manager.preferences_revision,
                    }
                    for entry in entries
                }
                self.last_tick = monotonic()
                self.ready.set()
                for listener in self.listeners:
                    listener.set()
                try:
                    async with asyncio.timeout(2):
                        await self.changed.get()
                    await asyncio.sleep(0.1)
                except TimeoutError:
                    pass
        finally:
            for m in subscribed:
                m.watchers.discard(self.changed)
            await self.reconcile_scans(scans, [])


@dataclass(frozen=True)
class EventServices:
    user_watchers: dict[str, int]
    announce_update: Callable[[], Awaitable[None]]
    operational_counts: Callable[[], dict]
    appearance_changed: Callable[[WebIdentity, int], None]


def install_catalog_events(
    app, connections, auth, origins, directory, read_budget, snapshot_budget, notifications
) -> EventServices:
    """Coalesced target invalidations. Browser reads each private HTTP view afresh."""
    feeds = {}
    watchers = {}
    user_watchers = {}
    health = EventHealth()
    updating = False
    flushed = asyncio.Event()

    def appearance_changed(owner, revision):
        feed = feeds.get((owner.user_id, owner.workspace_id))
        if feed and revision > feed.appearance_revision:
            feed.appearance_revision = revision
            for listener in feed.listeners:
                listener.set()

    async def announce_update():
        nonlocal updating
        updating = True
        # Keep one writer per socket. Wake the existing authenticated send loops
        # and wait for connected device-bound workbenches.
        for feed in feeds.values():
            for wake in feed.workbenches:
                wake.set()
        if any(feed.workbenches for feed in feeds.values()):
            await flushed.wait()

    def observe():
        entries = list(connections.active.values())
        online = sum(e.online and e.manager.synchronized and not e.rpc.closed.is_set() for e in entries)
        connecting = sum(not e.online and not e.rpc.closed.is_set() for e in entries)
        return {
            **health.summary(),
            "onlineTargets": online,
            "connectingTargets": connecting,
            "degradedTargets": len(entries) - online - connecting,
            "staleScans": sum(e.online and e.manager.scan_health.stale for e in entries),
            "degradedScans": sum(e.online and e.manager.scan_health.degraded for e in entries),
            **{key: connections.observations[key] for key in RUNTIME_COUNTERS},
            "stalledFeeds": sum(
                f.task.done() or monotonic() - f.last_tick > EVENT_STALL_SECONDS for f in feeds.values()
            ),
            "inFlightReads": sum(read_budget.owners.values()) + sum(snapshot_budget.owners.values()),
        }

    @app.websocket(EVENT_PATH)
    async def events(ws: WebSocket):
        from .browser_login import session_token

        token = session_token(ws)
        owner = auth.identity(token)
        if ws.headers.get("origin") not in origins or not owner or auth.requires_password_change(owner):
            await ws.close(code=1008)
            return
        device = owner.device_id
        protocols = ws.scope.get("subprotocols", [])
        if protocols != ["codex-rc-v2", "device." + device]:
            await ws.close(code=1008)
            return
        user_id = owner.user_id
        if (
            sum(watchers.values()) >= 64
            or watchers.get(device, 0) >= 4
            or user_watchers.get(user_id, 0) >= 12
        ):
            await ws.close(code=1013)
            return
        watchers[device] = watchers.get(device, 0) + 1
        user_watchers[user_id] = user_watchers.get(user_id, 0) + 1
        group = (user_id, owner.workspace_id)
        feed = feeds.get(group)
        if feed is None:
            feed = feeds[group] = OwnerEvents(connections, owner)
        wake = asyncio.Event()
        feed.listeners.add(wake)
        incoming = waiting = None
        stream = health.opened()
        try:
            await ws.accept(subprotocol="codex-rc-v2")
            if updating:
                await _notify_update(ws)
                return
            connections.restore_after_login(owner, directory)

            def valid_subscription():
                current = auth.identity(token)
                return (
                    current
                    and current.binding == owner.binding
                    and not auth.requires_password_change(current)
                )

            feed.workbenches[wake] = valid_subscription
            feed.wake()
            incoming = asyncio.create_task(ws.receive())
            previous = None
            appearance_revision = 0
            ping = None
            subscription = None
            transcript_stream = None
            previous_live = None
            previous_state = None
            previous_activity = None
            previous_collaboration = None
            await feed.ready.wait()
            while True:
                current_identity = auth.identity(token)
                if (
                    not current_identity
                    or current_identity.binding != owner.binding
                    or auth.requires_password_change(current_identity)
                ):
                    await ws.close(code=1008)
                    break
                if updating:
                    await _notify_update(ws)
                    break
                current = {}
                # Shared versions contain no private transcript. Recheck object and device
                # authorization on this stream immediately before each delivery.
                with connections.registry.repo.db() as db:
                    connections.registry.require_active(db, current_identity)
                    for target, version in feed.versions.items():
                        entry = connections.active.get(target)
                        if (
                            not entry
                            or not entry.online
                            or entry.manager.epoch != version["epoch"]
                            or not entry.manager.synchronized
                            or entry.rpc.closed.is_set()
                        ):
                            continue
                        try:
                            connections.registry.owned(db, current_identity, target)
                            connections.permitted(entry)
                        except (PermissionError, KeyError):
                            continue
                        current[target] = version
                # Answer only after revalidating this device on the next loop.
                # A probe has no target and never resets the selected transcript.
                if ping is not None:
                    async with asyncio.timeout(5):
                        await ws.send_json(
                            {"type": "workbench.pong", "schemaVersion": 2, "sequence": ping.sequence}
                        )
                    ping = None
                if current != previous:
                    async with asyncio.timeout(5):
                        await ws.send_json(
                            {
                                "type": "targets.changed",
                                "targets": current,
                                "schemaVersion": 2,
                                "transcriptRecoveryV1": True,
                            }
                        )
                    previous = current
                if feed.appearance_revision > appearance_revision:
                    appearance_revision = feed.appearance_revision
                    # Older clients already refresh the full appearance view on this frame.
                    update = MutesChanged(type="mutes.changed", schemaVersion=2, revision=appearance_revision)
                    async with asyncio.timeout(5):
                        await ws.send_json(update.model_dump())
                if subscription is not None and subscription.scope is not None and not incoming.done():
                    scope = subscription.scope
                    # This is the only transcript scope on this device-bound
                    # stream. Recheck identity and target immediately before
                    # reading cached text, independently of shared metadata.
                    latest_identity = auth.identity(token)
                    if (
                        not latest_identity
                        or latest_identity.binding != current_identity.binding
                        or auth.requires_password_change(latest_identity)
                    ):
                        await ws.close(code=1008)
                        break
                    state = None
                    target = scope.target
                    if current.get(target, {}).get("epoch") == scope.epoch:
                        try:
                            entry = connections.reader(latest_identity, target)
                            if entry.manager.epoch == scope.epoch:
                                state = attached_thread(entry.manager, scope.threadId)
                        except (PermissionError, KeyError, Conflict):
                            pass
                    if state is not previous_state:
                        # Reattachment after a gap must start with a bounded
                        # snapshot, even when the old and new IDs coincide.
                        previous_live = previous_activity = None
                        previous_state = state
                    projection = live_projection(state)
                    patch = live_patch(previous_live, projection)
                    # Only the authorized selection sees mode changes. These
                    # can arrive while idle, without a new turn or text delta.
                    updates = {}
                    if state is not None:
                        collaboration = {
                            "mode": state.collaboration.mode,
                            "revision": state.collaboration.verified_revision(state),
                        }
                        if previous_live is None or collaboration != previous_collaboration:
                            updates["collaboration"] = collaboration
                            previous_collaboration = collaboration
                    if subscription.activity:
                        activity = activity_projection(state)
                        if previous_live is None or activity != previous_activity:
                            updates["activity"] = activity
                            previous_activity = activity
                    if patch is not None or updates:
                        if transcript_stream is not None:
                            updates.update(transcript_stream.advance(previous_live, patch))
                        async with asyncio.timeout(5):
                            await ws.send_json(
                                {
                                    "type": "transcript.live",
                                    "schemaVersion": 2,
                                    "subscription": subscription.subscription,
                                    "targetId": target,
                                    "epoch": scope.epoch,
                                    "threadId": scope.threadId,
                                    **(patch or {"reset": False, "turns": []}),
                                    **updates,
                                }
                            )
                        previous_live = projection
                        if patch and patch["reset"] and state is not None:
                            connections.observations["transcriptResets"] += 1
                health.progress(stream)
                waiting = asyncio.create_task(wake.wait())
                done, _ = await asyncio.wait(
                    {incoming, waiting}, timeout=2, return_when=asyncio.FIRST_COMPLETED
                )
                waiting.cancel()
                await asyncio.gather(waiting, return_exceptions=True)
                waiting = None
                wake.clear()
                if incoming in done:
                    message = incoming.result()
                    if message.get("type") == "websocket.disconnect":
                        break
                    try:
                        frame = client_message(message.get("text"))
                        auth.limit(current_identity)
                    except HTTPException:
                        await ws.close(code=1013)
                        break
                    except (ValueError, TypeError):
                        await ws.close(code=1008)
                        break
                    if isinstance(frame, WorkbenchPing):
                        ping = frame
                    elif isinstance(frame, WorkbenchVisibility):
                        notifications.visibility(wake, owner, frame.visible)
                    elif subscription is None or frame.subscription > subscription.subscription:
                        subscription = frame
                        transcript_stream = (
                            TranscriptStream() if frame.scope and frame.transcriptRecoveryV1 else None
                        )
                        previous_state = previous_live = previous_activity = None
                    incoming = asyncio.create_task(ws.receive())
        except PermissionError:
            await ws.close(code=1008)
        except (TimeoutError, OSError):
            health.send_failures += 1
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            notifications.visibility(wake, owner, False)
            health.closed(stream)
            tasks = [task for task in (waiting, incoming) if task is not None]
            feed.listeners.discard(wake)
            if feed.workbenches.pop(wake, None) is not None:
                feed.wake()
                if updating and not any(f.workbenches for f in feeds.values()):
                    flushed.set()
            if not feed.listeners:
                feeds.pop(group, None)
                tasks.append(feed.task)
            watchers[device] -= 1
            if not watchers[device]:
                del watchers[device]
            user_watchers[user_id] -= 1
            if not user_watchers[user_id]:
                del user_watchers[user_id]
            # Release registrations before awaiting cancelled tasks, including when
            # the server cancels this WebSocket as it is disconnecting.
            for task in tasks:
                task.cancel()
            with move_on_after(2, shield=True):
                await asyncio.gather(*tasks, return_exceptions=True)

    return EventServices(user_watchers, announce_update, observe, appearance_changed)
