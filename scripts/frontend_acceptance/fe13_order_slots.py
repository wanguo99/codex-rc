"""F21-111, F21-131 and the device-local portion of F24-107 on isolated Python."""

import argparse
import asyncio
import json
from pathlib import Path
import unittest

from pair_evidence import resources
from pair_probe import receipts
from test_session_order import ORDER, preferences, version
from test_sessions import OTHER, T, metadata


HIDDEN = "filtered-out"
TERM = "receipt-"


def support_title_search(wire, searches):
    """The in-memory transport normally returns every saved row, including non-matches."""
    original = wire.send

    async def send(raw):
        message = json.loads(raw)
        params = message.get("params", {})
        if message.get("method") != "thread/list" or not params.get("searchTerm"):
            return await original(raw)
        assert params["currentAccountOnly"] is True and params["archived"] is False
        wire.calls.append(("thread/list", params))
        term = params["searchTerm"].casefold()
        searches.append(term)
        rows = [dict(metadata(T), name=wire.name, cwd=wire.cwd), *wire.indexed_created.values()]
        included = params.get("includedThreadIds")
        matches = [
            row
            for row in rows
            if term in row["name"].casefold() and (included is None or row["id"] in included)
        ]
        await wire.q.put(json.dumps(dict(id=message["id"], result=dict(data=matches, nextCursor=None))))

    wire.send = send


class OrderSlots(receipts.BrowserProbe):
    async def view(self, target):
        response = await self.a.get(preferences(target))
        self.assertEqual(response.status_code, 200)
        return response.json()

    async def reject_ranks(self, target, view):
        for wire in self.wires.values():
            wire.calls.clear()
        for field in ("body", "target", "preferences"):
            ranks = {T: 1}
            if field == "preferences":
                response = await self.a.patch(
                    preferences(target), json={**version(view), "data": dict(manualRanks=ranks)}
                )
            else:
                entry = dict(targetId=target, **version(view), positions={OTHER: 0, T: 1})
                body = dict(pinned=False, targets=[entry])
                (body if field == "body" else entry)["manualRanks"] = ranks
                response = await self.a.patch(ORDER, json=body)
            self.assertEqual(response.status_code, 422, field)
        self.assertFalse(any(m == "thread/list" for wire in self.wires.values() for m, _ in wire.calls))
        self.assertEqual(await self.view(target), view)

    async def move(self, target, view):
        child = await asyncio.create_subprocess_exec(
            "node",
            Path(__file__).with_suffix(".mjs"),
            receipts.FRONTEND,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            packet = dict(
                origin=self.origin,
                password=self.secret,
                target=target,
                old=T,
                second=OTHER,
                hidden=HIDDEN,
                term=TERM,
                **version(view),
            )
            out, errors = await asyncio.wait_for(child.communicate(json.dumps(packet).encode()), 85)
        finally:
            if child.returncode is None:
                child.kill()
                await child.wait()
        # Never copy browser request bodies, login input or raw errors into the receipt.
        result = json.loads(out) if out else {}
        self.assertEqual(child.returncode, 0, result.get("stage", "browser"))
        self.assertFalse(bool(errors))
        self.assertEqual(result["stage"], "done")
        self.assertEqual(result["writes"], 1)
        self.assertEqual(result["modes"], ["manual", "recent"])
        return result

    async def slots(self):
        target, peer = self.ids
        wire = self.wires["alpha"]
        wire.name = TERM + "first"
        for row, name in ((OTHER, TERM + "second"), (HIDDEN, "third")):
            wire.indexed_created[row] = dict(metadata(row, {"type": "notLoaded"}), name=name)
        searches = []
        for source in self.wires.values():
            support_title_search(source, searches)
        initial = await self.view(target)
        body = {**version(initial), "data": {**initial["data"], "manualOrder": [T, HIDDEN]}}
        response = await self.a.patch(preferences(target), json=body)
        self.assertEqual(response.status_code, 200)
        view = await self.view(target)
        self.assertEqual(view["data"]["manualOrder"], [T, HIDDEN])
        self.assertFalse(view.get("manualRanks"))
        before = await self.view(peer)
        await self.reject_ranks(target, view)
        result = await self.move(target, view)
        self.assertEqual(set(searches), {TERM})
        after = await self.view(target)
        self.assertEqual(after["revision"], view["revision"] + 1)
        self.assertEqual(after["data"]["manualOrder"], [OTHER, HIDDEN, T])
        self.assertEqual(after["manualRanks"], {OTHER: 0, T: 1})
        self.assertEqual(await self.view(peer), before)
        for source in self.wires.values():
            self.assertFalse(source.responses)
            self.assertFalse(
                any(
                    method.startswith("turn/")
                    or method
                    in {
                        "thread/start",
                        "thread/settings/update",
                        "thread/archive",
                        "thread/unarchive",
                        "thread/delete",
                    }
                    for method, _ in source.calls
                )
            )
        print(
            json.dumps(
                dict(
                    ids=["F21-111", "F21-131", "F24-107"],
                    browser=result,
                    rejected=3,
                    old="AH",
                    visible="AB",
                    readback="BHA",
                    peerUnchanged=True,
                    **resources(receipts.FRONTEND / "dist"),
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(OrderSlots("slots")).wasSuccessful())
