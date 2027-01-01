"""C afterFirst control. Locate H067 completion on both sides of the original cleanup."""

from candidate_controls import bound
from goal_flows import replace_once
import replay
import upload_request_origin_race as race

PAIR = race.origin.paths.PAIR


def fixtures():
    files = race.fixtures("C", True)
    text = files[PAIR].decode()
    # Make the ordering from the failed diagnostic repeatable. Never alter the original
    # 10s expectations for a visible notice, enabled upload button or directory guard.
    text = replace_once(
        text,
        "  const witness = {}",
        """  let pausedNow
  const waitForPause = new Promise(resolve => { pausedNow = resolve })
  const witness = {}""",
    )
    text = replace_once(
        text, "        if (late) gate.pause()", "        if (late) { gate.pause(); pausedNow() }"
    )
    text = replace_once(
        text,
        "    if (paused && !(gate.allowControl",
        """    if (witness.trigger && origin?.kind === 'H067' && origin.start > witness.trigger &&
        origin.frame >= profile.spans[2][0] && origin.frame < profile.spans[2][1]) await waitForPause
    if (paused && !(gate.allowControl""",
    )
    text = replace_once(
        text,
        "  await stage('finish')",
        """  await page.waitForFunction(() => window.destinationGate.inspect().witness.completed !== undefined)
  counts.flush = await page.evaluate(() => {
    const { requests, witness } = window.destinationGate.inspect()
    const op = requests.find(r => r.kind === 'H067' && r.start > witness.trigger && r.start < witness.control)
    return { completed: witness.completed, start: op?.start, delivered: op?.delivered }
  })
  await stage('finish')""",
    )
    return files | {PAIR: text.encode()}


def observations(raw, group, case):
    data = dict(raw)
    flush = data.pop("flush", {})
    race.origin.require(
        flush.keys() <= {"completed", "start", "delivered"}
        and type(flush.get("completed", False)) is bool
        and all(type(n) is int and 0 < n < 10000 for k, n in flush.items() if k != "completed"),
        "Invalid read completion",
    )
    return dict(race.observations(data, group, case), flush=flush)


def matches(case, page, host):
    after = page["flush"]
    return (
        case == "afterFirst"
        and race.origin.matches(case, page, host)
        and "completed" not in page["witness"]
        and after.get("completed") is True
        and any(
            r["kind"] == "H067"
            and r["role"] == "command"
            and r["start"] == after["start"]
            and r["status"] == 200
            and 0 < r.get("queued", 0) < after["delivered"]
            and "delivered" not in r
            for r in page["requests"]
        )
    )


def driver(group, strict):
    race.origin.require(group == "C" and strict, "C afterFirst only")
    d = race.driver(group, strict)
    d.__file__ = __file__
    d.fixtures = fixtures
    d.readout = bound(race.origin.paths.readout, observations=observations, matches=matches)
    return d


if __name__ == "__main__":
    cli = replay.parser(__doc__)
    cli.set_defaults(group="C", strict=True)
    with replay.interruptible():
        raise SystemExit(
            bound(race.origin.run, driver=driver, CASES=("afterFirst",), __file__=__file__)(cli.parse_args())
        )
