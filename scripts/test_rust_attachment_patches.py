"""P2-05. Read-only file approval contexts during an isolated synthetic resume."""

import json
from uuid import uuid4

from rust_diff import check
from rust_fixture import ACTIVE, SAVED, TURN, success
from test_rust_active_catalog import Directory, FIRST, LAST, main


MALFORMED = str(uuid4())


def patch(text):
    return [{"path": "sample.txt", "diff": text, "kind": {"type": "update"}}]


class Patches(Directory):
    async def rpc(self, ws, method, params):
        thread = params.get("threadId")
        if method != "thread/resume" or thread == ACTIVE:
            return await super().rpc(ws, method, params)
        context = {"threadId": thread, "turnId": TURN, "itemId": "file"}
        await ws.send(
            json.dumps(
                {"id": "callback-" + thread, "method": "item/fileChange/requestApproval", "params": context}
            )
        )
        for text in ["old revision", "latest revision"]:
            changes = patch(text)
            if thread == MALFORMED and text == "latest revision":
                changes[0]["kind"] = {"type": "unknown"}
            await ws.send(
                json.dumps(
                    {"method": "item/fileChange/patchUpdated", "params": context | {"changes": changes}}
                )
            )
        # Include a separate item so the missing-patch case is a nonempty
        # inline snapshot. No history fallback may supply the omitted file.
        items = [{"type": "agentMessage", "id": "answer", "text": "example", "completedAtMs": 1000}]
        if thread not in (FIRST, MALFORMED):
            text = "unrelated revision" if thread == LAST else "latest revision"
            items.append({"id": "file", "type": "fileChange", "changes": patch(text)})
        turn = {"id": TURN, "status": "inProgress", "items": items}
        return {"thread": self.meta(thread), "initialTurnsPage": {"data": [turn]}}

    def meta(self, thread):
        meta = super().meta(thread)
        if thread != ACTIVE and thread in self.loaded:
            meta["status"] = {"type": "active", "activeFlags": ["waitingOnApproval"]}
        return meta


async def patches(h):
    h.saved.update((SAVED, FIRST, LAST, MALFORMED))
    h.loaded.update((SAVED, FIRST, LAST, MALFORMED))
    await h.scan()
    for thread in (SAVED, FIRST, LAST, MALFORMED):
        view = success(await h.client.get(f"{h.base}/threads/{thread}/interactions"))
        check(view["attached"] and len(view["pending"]) == 1, "lost or duplicated replay")
        request = view["pending"][0]
        if thread in (LAST, MALFORMED):
            check(
                request.get("contextIncomplete")
                and "accept" not in request["options"]
                and "acceptForSession" not in request["options"],
                "conflicting patch remained approvable",
            )
        else:
            check(
                "latest revision" in request.get("diff", "")
                and "old revision" not in request["diff"]
                and "accept" in request["options"],
                "missing or stale patch context",
            )
    check(h.attached() == sorted(h.loaded) and not h.responses, "unexpected native dispatch")


if __name__ == "__main__":
    main({"patches": patches}, Patches)
