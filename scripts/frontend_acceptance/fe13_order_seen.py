"""F21-112. Cross-target ranks survive both an old client's edit and a browser seen edit."""

import argparse
import asyncio
import json
from pathlib import Path
import unittest

from pair_evidence import resources
from pair_probe import receipts
from test_session_order import preferences, version
from test_sessions import T


class OrderSeen(receipts.BrowserProbe):
    narrow = False

    async def read(self, target):
        response = await self.a.get(preferences(target))
        self.assertEqual(response.status_code, 200)
        return response.json()

    async def verify(self):
        web = receipts.FRONTEND
        alpha, beta = self.ids
        child = await asyncio.create_subprocess_exec(
            "node",
            Path(__file__).with_suffix(".mjs"),
            web,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )

        async def stage(**data):
            child.stdin.write((json.dumps(data) + "\n").encode())
            await child.stdin.drain()
            line = await child.stdout.readline()
            self.assertTrue(line, "Browser exited before reporting the requested checkpoint")
            result = json.loads(line)
            self.assertEqual(result["step"], data["step"])
            return result

        async def reply(number, last=None):
            wire = self.wires["alpha"]
            item = dict(id=f"reply-{number}", type="agentMessage", text=f"Reply {number}")
            params = dict(threadId=T, turnId="turn", item=item)
            await wire.q.put(json.dumps(dict(method="item/completed", params=params)))
            manager = self.runtime.active[alpha].manager
            async with asyncio.timeout(8):
                while True:
                    current = manager.require(T).summary()["lastAgentVersion"]
                    if current and current != last:
                        self.assertEqual(len(current), 24)
                        return current
                    await asyncio.sleep(0.02)

        try:
            async with asyncio.timeout(80):
                await stage(
                    step="sort",
                    origin=self.origin,
                    password=self.secret,
                    narrow=self.narrow,
                    targets=self.ids,
                    thread=T,
                )
                first, peer = await self.read(alpha), await self.read(beta)
                for rank, item in enumerate((peer, first)):
                    self.assertEqual(item["revision"], 1)
                    self.assertEqual(item["manualRanks"], {T: rank})
                    self.assertEqual(item["data"], dict(pins=[], seen={}, manualOrder=[T]))
                # A second client still sends the three pre-rank fields. Exercise
                # the combined edit directly, without changing a browser request.
                prior = await reply(1)
                await stage(step="unread")
                legacy = dict(pins=[], seen={T: prior}, manualOrder=[])
                changed = await self.a.patch(preferences(alpha), json={**version(first), "data": legacy})
                self.assertEqual(changed.status_code, 200)
                revised = dict(first, revision=2, data=legacy)
                self.assertEqual(changed.json(), revised)
                self.assertEqual(await self.read(alpha), revised)
                self.assertEqual(await self.read(beta), peer)
                await stage(step="legacy", revised=revised)
                seen = await reply(2, prior)
                observed = await stage(step="mark", seen=seen)
                self.assertEqual(await child.wait(), 0)
        finally:
            if child.returncode is None:
                child.terminate()
                await child.wait()
        final = dict(revised, revision=3, data=dict(legacy, seen={T: seen}))
        self.assertEqual(await self.read(alpha), final)
        self.assertEqual(await self.read(beta), peer)
        with self.app.state.repository.db() as db:
            rows = db.execute("SELECT target_id, revision, data FROM central_preferences").fetchall()
            self.assertEqual(db.execute("SELECT COUNT(*) FROM central_operations").fetchone()[0], 0)
        self.assertEqual(len(rows), 2)
        for target, revision, raw in rows:
            expected = {alpha: final, beta: peer}[target]
            self.assertEqual(revision, expected["revision"])
            self.assertEqual(json.loads(raw), dict(expected["data"], manualRanks=expected["manualRanks"]))
        for source in self.wires.values():
            self.assertFalse(source.responses)
            self.assertFalse(
                any(
                    method.startswith("turn/")
                    or method
                    in {
                        "thread/start",
                        "thread/delete",
                        "thread/settings/update",
                        "thread/goal/set",
                        "thread/goal/clear",
                    }
                    for method, _ in source.calls
                )
            )
        print(
            json.dumps(
                dict(
                    id="F21-112",
                    frontend=web.name,
                    narrow=self.narrow,
                    seenVersions=2,
                    revisions=[3, 1],
                    ranks=[1, 0],
                    **observed,
                    **resources(web / "dist"),
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--narrow", action="store_true")
    if not __debug__:
        parser.error("Run with assertions enabled")
    probe = OrderSeen("verify")
    probe.narrow = parser.parse_args().narrow
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(probe).wasSuccessful())
