"""W22-224 and H015/H016/E08 with real ASGI clients and a local notification sink."""

from unittest.mock import patch

import test_commercial_runtime_events as runtime
from catalog_fixture import CatalogFixture
from test_personal_sync import APPEARANCE, SETTINGS
from test_sessions import T


class LayoutEvents(CatalogFixture):
    peer = runtime.RuntimeEvents.peer
    subscribe = runtime.RuntimeEvents.subscribe
    attached = runtime.RuntimeEvents.attached
    expect_no_appearance_update = runtime.RuntimeEvents.expect_no_appearance_update

    async def test_stage_only(self):
        self.alpha, self.beta = [self.runtime.active[target] for target in self.ids]
        peer = self.peer()
        streams = [await self.subscribe(client) for client in (self.a, peer)]
        other = runtime.Workspace(self, self.b)
        await other.event()
        await self.attached()
        enabled = await self.a.put("/api/v2/notifications", json={"barkKey": "fixture-only"})
        self.assertEqual(enabled.status_code, 200)
        service = self.app.state.notifications
        with (
            patch("codex_rc.server.notifications.post", return_value=200) as sink,
            patch.object(service, "mutes_changed", wraps=service.mutes_changed) as invalidate,
        ):
            initial = await self.a.put(APPEARANCE, json=dict(revision=0, settings=SETTINGS))
            self.assertEqual(initial.status_code, 200)
            for stream in streams:
                await self.expect_no_appearance_update(stream)
            before = (await peer.get(APPEARANCE)).json()
            self.assertEqual(before["settings"]["planStageOrder"], "reverse")
            service.enqueue(self.alpha, T, "complete", "fixture-only")
            queued = service.queue.get_nowait()
            self.assertEqual(queued[1][-1], "fixture-only")
            settings = dict(before["settings"], planStageOrder="unfinished")
            changed = await self.a.put(APPEARANCE, json=dict(revision=1, settings=settings))
            self.assertEqual(changed.status_code, 200)
            for stream in streams:
                self.assertEqual(
                    await stream.event("mutes.changed"),
                    {"type": "mutes.changed", "schemaVersion": 2, "revision": 2},
                )
            current = (await peer.get(APPEARANCE)).json()
            self.assertEqual(current, dict(revision=2, settings=settings))
            stale = await peer.put(APPEARANCE, json=before)
            self.assertEqual(stale.status_code, 409)
            repeated = await peer.put(APPEARANCE, json=current)
            self.assertEqual(repeated.status_code, 200)
            self.assertEqual((await self.a.get(APPEARANCE)).json(), dict(revision=3, settings=settings))
            for stream in (*streams, other):
                await self.expect_no_appearance_update(stream)
            invalidate.assert_not_called()
            sink.assert_not_called()
            await service.deliver(*queued)
            sink.assert_called_once()
