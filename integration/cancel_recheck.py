"""INT-045. Distinguish an actual preflight response from a controlled cancellation."""

from batch import require
from candidate_controls import bound
import current_goals as goals
from goal_flows import REGISTRY_017, replace_once
import paired
import replay

CONTROL = "cancel-preflight"
OBSERVED = "observe-preflight"
BACKGROUND = "background-preflight"
LABELS = {
    CONTROL: "INT.control.cancelled",
    OBSERVED: "INT.control.observed",
    BACKGROUND: "INT.control.background",
}

START = """    const monitor = step === 'plan'
    const later = new Set()
    const entered = Promise.withResolvers()
    const flushed = Promise.withResolvers()
    let server, aborted = false
    const failure = q => {
      if (q === chosen) aborted = true
    }
    const observe = q => {
      if (chosen && q !== chosen && q.url() === control && q.method() === 'GET') later.add(q)
    }
    if (monitor) {
      page.on('requestfailed', failure)
      page.on('request', observe)
    }
    let held = false,"""

DELIVERY = """        if (!monitor) return await route.fulfill({ response })
        server = await response.json()
        if (response.status() !== 200 || response.headers()['x-rc-stub'] === 'true' ||
            server.targetId !== target || server.epoch !== epoch || server.thread.id !== id ||
            !server.thread.attached || server.thread.collaborationMode !== 'plan') {
          throw Error('unexpected service control')
        }
        __DELIVER__
        flushed.resolve(response.status())
        } catch (error) {
          if (!monitor) throw error
          flushed.reject(error)
        }"""

RESPONSE = """      monitor ? Promise.all([
        // Keep the original Playwright deadline. Before requestfailed we accept
        // only the chosen response. After it we need a later GET and its reply.
        page.waitForResponse(r => aborted ? later.has(r.request()) : r.request() === chosen),
        flushed.promise,
      ]).then(async ([actual, status]) => {
        const update = await actual.json()
        const same = !!server.thread.modeRevision && update.thread.modeRevision === server.thread.modeRevision
        recordFailureCounts({ status, aborted: Number(aborted), fresh: Number(same), writes: ids.length })
        if (aborted && chosen.failure()?.errorText !== 'net::ERR_ABORTED') throw Error('unexpected failure')
        if (!same || actual.status() !== 200 || actual.headers()['x-rc-stub'] === 'true' ||
            aborted !== later.has(actual.request())) {
          throw Error('unverified control')
        }
        return actual
      }).finally(() => {
        page.off('request', observe)
        page.off('requestfailed', failure)
      }) :
      page.waitForResponse((r) => r.request() === chosen),"""


def inject(text, case):
    delivery = "await route.abort('aborted')" if case == CONTROL else "await route.fulfill({ response })"
    for old, new in (
        ("    let held = false,", START),
        (
            "        chosen = route.request()",
            "        chosen = route.request()\n        entered.resolve()\n        try {",
        ),
        ("        await route.fulfill({ response })", DELIVERY.replace("__DELIVER__", delivery)),
        ("      page.waitForResponse((r) => r.request() === chosen),", RESPONSE),
        ("'W19-256'", repr(LABELS[case])),
    ):
        text = replace_once(text, old, new)
    if case == BACKGROUND:
        # Observe a competing GET before the action. Do not start our own H086.
        text = replace_once(
            text,
            "      select(label),",
            "      monitor ? entered.promise.then(() => select(label)) : select(label),",
        )
    if case == CONTROL:
        text = replace_once(text, "  let reads = 0", "  let observed\n  let reads = 0")
        text = replace_once(text, "recordFailureCounts({ status,", "recordFailureCounts(observed = { status,")
        marker = "  await alert.filter({ hasText: '请先退出 Plan 模式' }).waitFor()"
        text = replace_once(
            text,
            marker,
            marker
            + """.catch(async error => {
    const visible = async hasText => Number(await alert.filter({ hasText }).isVisible())
    recordFailureCounts({
      ...observed,
      alerts: await alert.count(),
      network: await visible('网络连接异常'),
      blocked: await visible('目标暂不可修改'),
      plan: await visible('请先退出 Plan 模式'),
      writes: ids.length,
    })
    throw error
  })""",
        )
    return "import { recordFailureCounts } from './registry_fixture.mjs'\n" + text


def install(src, scenarios, group):
    cases = set(scenarios) - {"clients"}
    require(
        cases in ({CONTROL}, {OBSERVED}, {BACKGROUND}, {goals.TRANSPORT}),
        "Separate cancellation and original attempts",
    )
    select = bound(goals.select_goals, COMMON=goals.COMMON | {"registry_fixture.mjs": REGISTRY_017})
    if goals.TRANSPORT not in cases:
        select(src, ["clients", "goalcheck-preflight"], group)
        path = src / "scripts/frontend_acceptance/goal_preflight_pair.mjs"
        path.write_text(inject(path.read_text(), next(iter(cases))))
    else:
        select(src, scenarios, group)


def assess(row, report):
    if row["case"] not in (CONTROL, OBSERVED, BACKGROUND):
        return True
    expected = [*goals.PREFIX, LABELS[row["case"]], "W19-575", "W19-576", "FE8.intents", "FE3.account.scope"]
    counts = report.get("failureCounts")
    return (
        row["checks"] == expected
        and isinstance(counts, dict)
        and counts.get("aborted") in ((0, 1) if row["case"] == OBSERVED else (1,))
        and counts == {"status": 200, "aborted": counts["aborted"], "fresh": 1, "writes": 0}
        and all(type(v) is int for v in counts.values())
    )


def main():
    parser = replay.parser(__doc__)
    parser.add_argument("--groups", choices=list("ABCD"), nargs="+", default=["D"])
    parser.add_argument("--views", choices=("desktop", "touch"), nargs="+", default=["desktop", "touch"])
    mode = parser.add_mutually_exclusive_group()
    for flag, case, help_text in (
        ("--controlled", CONTROL, "Separate route.abort network control"),
        ("--observe", OBSERVED, "Match browser cancellation and successor"),
        ("--background", BACKGROUND, "Require in-flight H086 before action"),
    ):
        mode.add_argument(flag, action="store_const", const=case, dest="probe", help=help_text)
    args = parser.parse_args()
    args.cases = [args.probe or goals.TRANSPORT]
    args.engines = ["chromium"]
    return replay.run(
        args,
        select_goals=install,
        assess=assess,
        cases={key: paired.CASES["goalcheck-preflight"] for key in (CONTROL, OBSERVED, BACKGROUND)},
    )


if __name__ == "__main__":
    raise SystemExit(main())
