"""P4-03. Use in-memory native goal files on isolated SSH accounts only."""

from test_goal_files import GoalFileRpc

from rust_diff import check
from rust_fixture import success
from test_rust_task_progress import Progress
from test_rust_capabilities import HOME, main
from test_rust_intent import hidden

WRITE = "fs/writeFile"
READ = "fs/readFile"
SET = "thread/goal/set"
TEXT = "核验🙂" * 1500


class Files(Progress):
    new_target = None
    notice = False
    collision = False

    async def rpc(self, ws, method, p):
        if method.startswith("fs/"):
            check(ws is not self.reader, "unexpected reader")
            if method == "fs/createUniqueDirectory" and self.collision:
                self.fs.directories.add(p["path"])
            if method == READ and self.new_target:
                self.goal, self.new_target = self.new_target, None
                if self.notice:
                    await self.emit("thread/goal/updated", threadId=self.threads[0], goal=self.goal)
            return self.fs.respond(method, p)
        return await super().rpc(ws, method, p)


async def verify(t, peer, other):
    h, c = t.host, t.client
    h.fs = GoalFileRpc(HOME)
    initial = h.account
    root = t.thread(0)
    url = root + "/goal"
    detail = root + "/details?section=goal"

    async def resume():
        check(success(await t.resume(0, t.body()))["state"] == "confirmed", "resume")

    async def switch(identity):
        h.loaded.clear()
        await t.switch(identity)
        await resume()

    async def submit(b, expected="confirmed"):
        r = success(await c.patch(url, json=b))
        check(r["state"] == expected and r["action"] == "goal", ("goal", b["change"], r["state"], expected))
        check(HOME not in str(r) and "核验" not in str(r), "private receipt")
        check(success(await peer.patch(url, json=b)) == r, "duplicate")

    async def read():
        v = success(await peer.get(detail))
        check(HOME not in str(v), "private reference")
        return v["goal"]

    async def goal():
        return (await read())["goal"]

    def change(v, action, **args):
        return t.body(change=action, expectedUpdatedAt=v["updatedAt"], expectedRevision=v["revision"], **args)

    def create():
        return t.body(change="create", objective=TEXT, useAttachment=True)

    async def unavailable():
        g = await goal()
        check(g["attachment"] == "unavailable" and not g["objective"], "unsafe file access")

    await resume()
    body = create()
    hidden(await other.patch(url, json=body))
    h.collision = True
    await submit(create(), "rejected")
    check(not h.calls(WRITE) and not h.calls(SET), "directory collision")
    h.collision = False
    await submit(body)
    (f,) = h.fs.files
    check(h.fs.files[f] == TEXT.encode() and body["operationId"] not in f, "file content")
    reference = f"Read the Codex goal objective file at {f} before continuing."
    check(h.goal["objective"] == reference, "native reference")
    check(len(h.calls(SET)) == len(h.calls(WRITE)) == 1, "write replay")
    before = await goal()
    check(before["objective"] == TEXT and before["attachment"] == "file", "verified expansion")
    h.new_target = dict(h.goal, tokensUsed=73, timeUsedSeconds=4)
    check(await goal() == dict(before, tokensUsed=73, timeUsedSeconds=4), "file read lost latest usage")
    before = await goal()
    await switch("other-synthetic")
    count = len(h.calls("fs/getMetadata"))
    await unavailable()
    check(len(h.calls("fs/getMetadata")) == count, "foreign account read")
    await switch(initial)
    check((await goal()) == before, "account restore")

    count = len(h.calls(READ))
    h.fs.links.add(HOME)
    await unavailable()
    h.fs.links.clear()
    h.fs.metadata[f] = dict(isSymlink=False, isDirectory=False, isFile=True, sizeBytes=120001)
    await unavailable()
    check(len(h.calls(READ)) == count, "unbounded read")
    h.fs.metadata.clear()
    for notify in [False, True]:
        saved = h.goal
        h.new_target = dict(saved, objective="different")
        h.notice = notify
        check(await read() is None, "changed during read")
        h.goal = saved
    h.notice = False
    await submit(t.body(change="pause", expectedUpdatedAt=before["updatedAt"]), "rejected")
    await submit(change(before, "pause"))
    paused = await goal()
    h.fs.files[f] = b"unverified"
    await unavailable()
    await submit(change(paused, "resume"), "rejected")
    check(len(h.calls(SET)) == 2, "corrupt file accepted")
    h.fs.files[f] = TEXT.encode()
    await submit(change(paused, "resume"))
    current = await goal()
    edit = change(current, "edit", objective="🙂" * 30000, useAttachment=True)
    await submit(edit)
    updated = await goal()
    check(
        updated["objective"] == edit["objective"] and len(h.fs.files) == 2 and len(h.calls(WRITE)) == 2,
        "new file",
    )
    h.new_target = dict(h.goal, objective="other client")
    await submit(change(updated, "edit", objective="short"), "rejected")
    check(h.goal["objective"] == "other client" and len(h.calls(SET)) == 4, "silent change overwritten")
    h.goal = dict(h.goal, objective=reference)
    h.fs.files[f] = b"unverified"
    await unavailable()
    await submit(change(await goal(), "clear"))
    check(await goal() is None and len(h.calls("thread/goal/clear")) == 1, "clear")
    b = create()
    async with h.hold("fs/readDirectory", [peer.patch(url, json=b)]) as jobs:
        h.pause = None
        success(await peer.post("auth/logout"))
    check(jobs[0].result().status_code == 403, "revoked device")
    check(success(await c.get(t.record(b)))["state"] == "rejected", "revoked operation")
    check(len(h.calls(WRITE)) == 2 and len(h.calls(SET)) == 4, "revoked file write")
    check(not h.calls("turn/start") and not h.calls("turn/steer"), "unsolicited work")


if __name__ == "__main__":
    main(Files, verify)
