"""INT-046. Select the pinned two-peer and H045 probes in a disposable FE fixture."""

from pathlib import Path

from batch import require
from candidate_controls import bound
import current_goals as goals
from goal_flows import REGISTRY_017, replace_once
from goal_reentry_fixture import END, START
from scripts.build.common import digest


PEER = "interaction_pair.mjs"
PEER_SHA = "8d3af1986ac4219b13f91007e2ddee2d88417735bb1b420dfe6ea4f7e791f409"
HELPER = "preview_pair.mjs"
IMPORT = "import { recordFailureCounts as record } from './registry_fixture.mjs'\n"
ORIGINAL = """      const targets = page.waitForResponse(api + 'targets')
      await page.goto(origin)
      const session = await login(page, 'admin', password, activate)
      peer.device = session.deviceId
      const target = one((await (await targets).json()).items)"""
OBSERVED = """      watchPeer(page)
      const [target, session] = await startPeer(page, origin, api, () => login(page, 'admin', password, activate))
      peer.device = session.deviceId"""
DISMISS = """    return preview({ page, view, input, api, scope, reads, ids, signal, deny,
      denied: () => denied, check, record })"""


def dismissal(text):
    require(
        text.count(START) == text.count(END) == 1 and text.index(START) < text.index(END), "Changed probe"
    )
    return (
        IMPORT
        + "import { preview } from './preview_pair.mjs'\n"
        + text.split(START)[0]
        + DISMISS
        + text.split(END)[1]
    )


def install(src, scenarios, group):
    require(
        not (src / ".git").exists()
        and group in ("B", "C", "D")
        and set(scenarios) in ({"clients"}, {"clients", goals.DISMISSED}),
        "Separate INT-046 on an isolated fixture",
    )
    folder = src / "scripts/frontend_acceptance"
    peer = folder / PEER
    helper = folder / HELPER
    require(
        not helper.exists()
        and digest(peer) == PEER_SHA
        and digest(folder / "registry_fixture.mjs") == REGISTRY_017,
        "Review changed two-device probe",
    )
    text = replace_once(peer.read_text(), ORIGINAL, OBSERVED)
    select = bound(
        goals.select_goals,
        COMMON=goals.COMMON | {"registry_fixture.mjs": REGISTRY_017},
        observe_dismissal=dismissal,
    )
    select(src, scenarios, group)
    helper.write_bytes(Path(__file__).with_name(HELPER).read_bytes())
    peer.write_text(
        IMPORT
        + "import { startPeer, tracePeers } from './preview_pair.mjs'\n"
        + "const watchPeer = tracePeers(record)\n"
        + text
    )


def assess(row, report):
    counts = report.get("failureCounts")
    if not isinstance(counts, dict) or not all(type(n) is int and n >= 0 for n in counts.values()):
        return False
    if row["case"] == goals.DISMISSED:
        return (
            counts.keys() == {"denied", "unrelated", "restored", "goalReads", "writes"}
            and counts["denied"] > 0
            and counts["restored"] == counts["goalReads"] == 1
            and counts["writes"] == 0
        )
    if row["case"] != "clients":
        return False
    if counts.keys() != {"events", "latestEvent", "replies"} | {
        key + suffix for suffix in "ABCD" for key in ("sent", "reply", "events", "status")
    }:
        return False
    order = [counts[key + suffix] for suffix in "ABCD" for key in ("sent", "reply")]
    return (
        counts["replies"] == 4
        and counts["events"] > 0
        and order[0] > 0
        and order == sorted(set(order))
        and order[-1] <= counts["events"] + len(order)
        and counts["latestEvent"]
        == next(n for n in range(counts["events"] + len(order), 0, -1) if n not in order)
        and all(counts["events" + k] == counts["reply" + k] - 2 * i for i, k in enumerate("ABCD", 1))
        and [counts["status" + key] for key in "ABCD"] == [200, 200, 409, 200]
    )


def main():
    import paired
    import replay

    parser = replay.parser(__doc__)
    parser.add_argument("--groups", choices=list("BCD"), nargs="+", default=["B", "D"])
    parser.add_argument("--engines", choices=paired.ENGINES, nargs="+", default=["chromium"])
    parser.add_argument("--views", choices=("desktop", "touch"), nargs="+", default=["desktop", "touch"])
    parser.add_argument("--clients-only", action="store_true")
    args = parser.parse_args()
    if "C" in args.groups and not args.clients_only:
        parser.error("Use --clients-only for the original Web")
    args.cases = ["clients"] if args.clients_only else [goals.DISMISSED]
    return replay.run(args, select_goals=install, assess=assess)


if __name__ == "__main__":
    raise SystemExit(main())
