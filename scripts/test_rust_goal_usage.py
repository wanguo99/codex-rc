"""P4-04. Latest matching goal counters never replace edit guards."""

from rust_fixture import success, eventually
from rust_diff import check
from test_rust_task_progress import Progress
from test_rust_capabilities import main


async def verify(t, peer, other):
    h = t.host
    tid = h.threads[0]
    h.goal = dict(
        threadId=tid,
        createdAt=1,
        updatedAt=10,
        status="active",
        objective="fixture",
        tokenBudget=500,
        tokensUsed=10,
        timeUsedSeconds=1,
    )

    async def notice(**kw):
        await h.emit("thread/goal/updated", threadId=tid, goal=h.goal | kw)

    async def read(a=peer):
        d = success(await a.get(t.thread(0) + "/details?section=goal"))
        return d["thread"]["goalRevision"], d["goal"]["goal"]

    async with h.hold("thread/resume", [t.resume(0, t.body())]) as jobs:
        await notice(tokensUsed=30)
        await h.emit("thread/goal/cleared", threadId=tid)
        await notice(updatedAt=11, tokensUsed=25, timeUsedSeconds=3)
    check(success(jobs[0].result())["state"] == "confirmed", "resume")
    seq, g = await read()
    check(
        (seq, g["updatedAt"], g["tokensUsed"], g["timeUsedSeconds"]) == (3, 10, 25, 3),
        ("pair", seq, g["tokensUsed"]),
    )
    check(await read(t.client) == (seq, g), "repeat")
    h.goal["updatedAt"] = 12
    _, v = await read()
    check((v["tokensUsed"], v["timeUsedSeconds"], v["revision"]) == (10, 1, g["revision"]), "new read")

    async def next_view():
        nonlocal seq
        seq += 1

        async def ready():
            # Wait for the native reader to deliver the notice before querying a snapshot.
            d = success(await peer.get(t.thread(0) + "/control"))
            return d["thread"]["goalRevision"] == seq

        await eventually(ready)
        n, x = await read()
        check(seq == n, "goal changed during read")
        return x

    for item in [
        dict(threadId="another"),
        dict(tokenBudget=123),
        dict(createdAt=2),
        dict(status="paused"),
        dict(tokensUsed=True),
        dict(timeUsedSeconds=-1),
        dict(tokensUsed=9),
        dict(timeUsedSeconds=0),
        dict(tokensUsed="30"),
        dict(updatedAt=11),
    ]:
        await notice(**(dict(tokensUsed=30, timeUsedSeconds=4) | item))
        check(await next_view() == v, ("bad pair", item))
    await notice(tokensUsed=30)
    check(await next_view() == dict(v, tokensUsed=30), "fresh")
    await h.emit("thread/goal/cleared", threadId=tid)
    check(await next_view() == v, "clear")
    await h.emit(
        "thread/tokenUsage/updated",
        threadId=tid,
        turnId="sample",
        tokenUsage=dict(total=dict(totalTokens=800)),
    )
    check((await read())[1] == v, "thread stats")
    check(not h.calls("turn/start") and not h.calls("thread/goal/set"), "implicit write")


if __name__ == "__main__":
    main(Progress, verify)
