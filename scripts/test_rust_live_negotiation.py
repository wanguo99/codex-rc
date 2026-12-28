"""P2-08. Recovery is negotiated per socket and per selected subscription."""

import json
import re

from rust_diff import check
from rust_fixture import ACTIVE, SAVED
from test_rust_live_scope import Live, latest, main


VERSION = {"streamId", "seq", "baseSeq", "resetReason"}


def plain(frame):
    check(VERSION.isdisjoint(frame), "unexpected recovery fields")


def comparable(frame):
    return {key: value for key, value in frame.items() if key not in VERSION and key != "subscription"}


async def initial(channel, **options):
    view = await channel.select(transcriptRecoveryV1=True, **options)
    check(
        re.fullmatch(r"[0-9a-f]{32}", view["streamId"])
        and view["seq"] == 1
        and view["resetReason"] == "initial"
        and "baseSeq" not in view,
        "invalid first reset",
    )
    return view


async def simultaneous(h):
    async with h.stream() as modern, h.stream() as legacy:
        check(modern.recovery and legacy.recovery, "missing server capability")
        old = await legacy.select()
        plain(old)
        new = await initial(modern)
        check(comparable(old) == comparable(new), "different selected projection")
        await h.delta(" more")
        left, right = await modern.live(), await legacy.live()
        plain(right)
        check(
            comparable(left) == comparable(right)
            and latest(left)["delta"] == " more"
            and left["streamId"] == new["streamId"],
            "divergent dual subscription",
        )
        # The second socket opts in while the first explicitly opts out.
        other = await initial(legacy)
        check(
            other["streamId"] != new["streamId"] and latest(other)["text"] == h.answer + " more",
            "reused stream",
        )
        plain(await modern.select(transcriptRecoveryV1=False))
        await h.delta(" again")
        left, right = await modern.live(), await legacy.live()
        plain(left)
        check(
            comparable(left) == comparable(right)
            and latest(right)["delta"] == " again"
            and right["streamId"] == other["streamId"],
            "opt-out leaked to another tab",
        )
    check(h.attached() == [ACTIVE], "subscription negotiation affected native attachment")


async def renewed(h):
    async with h.stream() as channel:
        first = await initial(channel)
        await h.delta(" progress")
        await channel.live()
        second = await initial(channel)
        check(
            second["streamId"] != first["streamId"] and latest(second)["text"] == h.answer + " progress",
            "same-scope subscription did not restart",
        )
    async with h.stream() as replacement:
        ordinary = await replacement.select()
        plain(ordinary)
        third = await initial(replacement)
        check(
            third["streamId"] not in {first["streamId"], second["streamId"]}
            and comparable(third) == comparable(ordinary),
            "carried negotiation across disconnect",
        )
        await replacement.quiet()
    check(h.attached() == [ACTIVE], "reopening a workbench resumed native thread")


async def cleared(h):
    async with h.stream() as page:
        active = await initial(page)

        async def clear(number):
            await page.ws.send(
                json.dumps(
                    dict(
                        type="transcript.subscribe",
                        subscription=number,
                        scope=None,
                        transcriptRecoveryV1=True,
                    )
                )
            )
            await page.quiet()

        await clear(page.subscription)
        await h.delta(" still subscribed")
        same = await page.live()
        check(same["streamId"] == active["streamId"] and same["seq"] == 2, "stale clear won")
        page.subscription += 1
        await clear(page.subscription)
        await h.delta(" while cleared")
        await page.quiet()
        blank = await initial(page, thread=SAVED, activity=True)
        check(
            blank["turns"] == [] and blank.get("activity") is None and "collaboration" not in blank,
            "dormant selection exposed retained fields",
        )
        await clear(page.subscription - 1)
        await h.delta(" while elsewhere")
        await page.quiet()
        regular = await page.select()
        plain(regular)
        fresh = await initial(page)
        check(
            len({view["streamId"] for view in (active, blank, fresh)}) == 3,
            "cleared or dormant scope retained stream",
        )
        check(comparable(fresh) == comparable(regular), "reselection lost live progress")
        check(
            latest(fresh)["text"] == h.answer + " still subscribed while cleared while elsewhere",
            "unselected page stopped native observation",
        )
    check(h.attached() == [ACTIVE], "clearing a subscription changed native state")


if __name__ == "__main__":
    main({fn.__name__: fn for fn in (simultaneous, renewed, cleared)}, Live)
