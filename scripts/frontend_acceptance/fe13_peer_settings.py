"""F19-016: observe a second device's changes on two isolated targets sharing a thread ID."""

import argparse
import asyncio
import json
from pathlib import Path
import unittest
from uuid import uuid4

from pair_evidence import resources
from pair_probe import receipts
from test_sessions import OTHER, T

HERE = Path(__file__).parent
FIELDS = ("model", "modelProvider", "reasoningEffort", "serviceTier", "permissionProfile")


class SettingsPeer(receipts.BrowserProbe):
    narrow = False

    async def sync(self):
        target, peer = self.ids
        paths = {k: f"/api/v2/targets/{k}/threads/{T}" for k in self.ids}
        epoch = self.runtime.active[target].manager.epoch
        origin = self.origin
        wire = self.wires["alpha"]
        web = receipts.FRONTEND
        child = await asyncio.create_subprocess_exec(
            "node",
            HERE / "fe13_peer_settings.mjs",
            web,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )

        async def snapshot(key):
            response = await self.a.get(paths[key] + "/control")
            self.assertEqual(response.status_code, 200)
            body = response.json()
            self.assertEqual((body["targetId"], body["thread"]["id"]), (key, T))
            return {name: body["thread"].get(name) for name in FIELDS}

        async def send(payload):
            child.stdin.write((json.dumps(payload) + "\n").encode())
            await child.stdin.drain()
            answer = await child.stdout.readline()
            self.assertTrue(answer, "Missing browser observation")
            result = json.loads(answer)
            self.assertEqual(result["stage"], payload["stage"])
            return result

        async def update(**settings):
            body = dict(operationId=str(uuid4()), connectionEpoch=epoch, **settings)
            response = await self.a.patch(paths[target] + "/settings", json=body)
            self.assertEqual(response.status_code, 200)
            receipt = response.json()
            self.assertEqual(receipt["operationId"], body["operationId"])
            self.assertEqual(receipt["state"], "confirmed")

        async def native(thread, **settings):
            params = dict(threadId=thread, threadSettings=settings)
            await wire.q.put(json.dumps(dict(method="thread/settings/updated", params=params)))

        try:
            async with asyncio.timeout(110):
                ready = await send(
                    dict(
                        stage="ready",
                        origin=origin,
                        password=self.secret,
                        narrow=self.narrow,
                        paths=list(paths.values()),
                    )
                )
                before = await snapshot(peer)
                expected = await snapshot(target)
                self.assertEqual(expected["model"], "fixture")
                await update(model="fixture", effort="medium", serviceTier="priority")
                expected.update(reasoningEffort="medium", serviceTier="priority")
                await send(dict(stage="model", **expected))
                self.assertEqual(await snapshot(target), expected)
                self.assertEqual(await snapshot(peer), before)
                await update(permissions="fixture-safe")
                expected.update(permissionProfile="fixture-safe")
                await send(dict(stage="profile", **expected))
                self.assertEqual(await snapshot(target), expected)
                self.assertEqual(await snapshot(peer), before)
                # An external client changes a model. The native control reply must agree.
                wire.model = "fixture-updated"
                await native(T, model=wire.model, modelProvider="fixture-peer", effort="high")
                expected.update(model=wire.model, modelProvider="fixture-peer", reasoningEffort="high")
                await send(dict(stage="native", **expected))
                self.assertEqual(await snapshot(target), expected)
                self.assertEqual(await snapshot(peer), before)
                # Order the unrelated event before the final scoped notification.
                await native(OTHER, model="fixture-wrong", effort="low")
                await native(T, effort="medium", unrelatedField="ignore")
                expected.update(reasoningEffort="medium")
                result = await send(dict(stage="partial", **expected))
                self.assertEqual(await snapshot(target), expected)
                self.assertEqual(await snapshot(peer), before)
                state = self.runtime.active[target].manager.require(T)
                self.assertNotIn("unrelatedField", state.settings)
                self.assertEqual(await child.wait(), 0)
        finally:
            if child.returncode is None:
                child.terminate()
                await child.wait()
        writes = [
            (key, method, params)
            for key, source in self.wires.items()
            for method, params in source.calls
            if method.startswith("turn/")
            or method in {"thread/settings/update", "thread/start", "thread/delete"}
        ]
        self.assertEqual([row[:2] for row in writes], [("alpha", "thread/settings/update")] * 2)
        self.assertTrue(all(params["threadId"] == T for _, _, params in writes))
        self.assertEqual(writes[0][2]["effort"], "medium")
        self.assertEqual(writes[1][2]["permissions"], "fixture-safe")
        with self.app.state.repository.db() as db:
            rows = db.execute("SELECT target_id,thread_id,state FROM central_operations").fetchall()
            self.assertEqual([tuple(row) for row in rows], [(target, T, "confirmed")] * 2)
        print(
            json.dumps(
                dict(
                    id="F19-016",
                    engine=ready["engine"],
                    version=ready["version"],
                    narrow=self.narrow,
                    controls=result["controls"],
                    writes=len(writes),
                    **resources(web / "dist"),
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--narrow", action="store_true")
    probe = SettingsPeer("sync")
    probe.narrow = parser.parse_args().narrow
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(probe).wasSuccessful())
