"""Isolate request attribution on 018. Never reclassify a failed or missing report."""

import sys

from batch import require
from goal_flows import replace_once
import paired
import priority_018 as main
import priority_018_controls as controls
import replay
from scripts.build.common import digest

CLIENT = "8d3af1986ac4219b13f91007e2ddee2d88417735bb1b420dfe6ea4f7e791f409"
BASE = {
    "detail-joined": "coalesced",
    "report-observe": "report",
    "report-extra": "report",
    "report-bound": "report",
}
COMMANDS = {k: paired.CASES[v] for k, v in BASE.items()}


def guard(body, variable, receiver):
    # Register rejection handling at creation, then throw at the original use.
    start = f"const {variable} = page.waitForResponse(api + 'targets')"
    body = replace_once(body, start, start + ".then(value => ({value}), error => ({error}))")
    return replace_once(
        body,
        receiver,
        f"""(await (async () => {{
        const result = await {variable}
        if ('error' in result) throw result.error
        return result.value.json()
      }})())""",
    )


def reconnect(body):
    body = guard(body, "targets", "(await (await targets).json())")
    point = "  const previousRead = a.details.length"
    body = replace_once(
        body,
        point,
        point
        + """
  const subscribed = new WeakMap()
  a.page.on('request', q => {
    const stream = a.streams.at(-1)
    if (q.url() === a.path + '/interactions' && q.method() === 'GET' &&
        stream !== before && sameScope(stream?.selected, a) && !stream.closed)
      subscribed.set(q, stream)
  })""",
    )
    return replace_once(
        body,
        """  await until(() => a.details.length > previousRead)
  const fresh = await latest(a)""",
        """  const during = a.details.slice(previousRead).some(r => subscribed.get(r.request()) !== next)
  await until(() => a.details.length > previousRead && subscribed.get(a.details.at(-1).request()) === next)
  const fresh = await latest(a)
  const reply = a.details.at(-1)
  check(
    'INT018.reconnect.' + Number(during),
    subscribed.get(reply.request()) === next &&
      reply.request().headers()['x-rc-device'] === a.device &&
      JSON.stringify(await reply.json()) === JSON.stringify(fresh) &&
      fresh.epoch === a.epoch && !next.closed && sameScope(next.selected, a),
    '只接受重新订阅后同设备同会话 H091，另记关闭到订阅之间是否已有其他详情响应',
  )""",
    )


def joined(body):
    # Otherwise H070 can cancel the other fetch before there is any empty H091 to delay.
    body = controls.hold_detail(body)
    point = "      const original = window.fetch"
    body = replace_once(body, point, point + "\n      const available = Promise.withResolvers()")
    body = replace_once(
        body,
        "          state.released = true",
        "          available.resolve()\n          state.released = true",
    )
    body = replace_once(
        body, "            state.held++", "            state.held++\n            available.resolve()"
    )
    point = "          state.revision = Math.max(state.revision, data.revision)"
    return replace_once(body, point, point + "\n          await available.promise")


def reader(body):
    body = guard(body, "initial", "(await (await initial).json())")
    body = replace_once(body, "async function read(key, fire)", "async function read(key, fire, gate)")
    return replace_once(
        body,
        "    const [r] = await Promise.all([page.waitForResponse(h088 + key, { timeout: 18000 }), fire()])",
        """    const after = q => requests.indexOf(q) >= gate.index
    const match = response => response.url() === h088 + key &&
      (!gate?.bound || after(response.request()))
    const [r] = await Promise.all([page.waitForResponse(match, { timeout: 18000 }), fire()])
    if (gate) gate.after = after(r.request())""",
    )


def report(body, case):
    old = "  const invalid = await read('plan', () => signal('invalid'))"
    extra = (
        ""
        if case == "report-observe"
        else """
    const prior = await read('plan', () => activate(button(plan,'刷新')))
    assert.ok(!prior.planIssue && prior.thread.planReportId === repeat.thread.planReportId)
    assert.deepEqual(prior.plan, first.plan)"""
    )
    invocation = """  const gate = {index: Infinity, bound: BOUND}
  const invalid = await read('plan', async () => {EXTRA
    gate.index = requests.length
    await signal('invalid')
  }, gate)""".replace("BOUND", "true" if case == "report-bound" else "false").replace("EXTRA", extra)
    body = replace_once(body, old, invocation)
    marker = "  assert.deepEqual(invalid.plan, first.plan)"
    body = replace_once(body, "      (await regenerate.isEnabled()),", "      retryEnabled,")
    return replace_once(
        body,
        marker,
        marker
        + """
  const retryEnabled = await regenerate.isEnabled()
  const recorded = [gate.after,invalid.planIssue === '没有收到有效的阶段列表。',
    !!invalid.thread.planReportId,invalid.thread.planReportId !== repeat.thread.planReportId,
    count() === 5,retryEnabled].map(Number).join('')
  check('INT018.invalid.' + recorded, /^[01]{6}$/.test(recorded),
    '依次记录请求在信号后、空列表提示、编号存在、编号变化、五次写入、可重试')""",
    )


def prepare(src, cases, group):
    folder = src / "scripts/frontend_acceptance"
    pair = folder / "interaction_pair.mjs"
    require(
        digest(pair) == CLIENT and all(digest(folder / p) == v for p, v in controls.SCRIPTS.items()),
        "Changed 018 scripts",
    )
    pair.write_text(reconnect(pair.read_text()))
    if "detail-joined" in cases:
        fixture = folder / "interaction_coalesced_pair.mjs"
        fixture.write_text(joined(fixture.read_text()))
    for case in cases:
        if case.startswith("report-"):
            fixture = folder / "plan_fixture.mjs"
            fixture.write_text(reader(fixture.read_text()))
            fixture = folder / "fe11_report_pair.mjs"
            fixture.write_text(report(fixture.read_text(), case))


def check_ids(case, tags):
    if case == "detail-joined":
        return tuple(tags) == controls.expect("hold-detail")
    if case == "report-extra":
        return False
    expected = list(main.expected()["clients" if case == "clients" else "report"])
    index = expected.index("FE7-reconnect" if case == "clients" else "W19-357.invalid")
    allowed = (
        ("INT018.reconnect.0", "INT018.reconnect.1") if case == "clients" else ("INT018.invalid.111111",)
    )
    return len(tags) > index and tags[index] in allowed and tags[:index] + tags[index + 1 :] == expected


def assess(row, raw):
    view = "touch" if row["view"] == "touch" else "mouse"
    return bool(
        row["passed"]
        and check_ids(row["case"], row["checks"])
        and any(x.get("input") == view for x in raw["checks"])
    )


def run(args):
    require(digest(args.pins) == digest(main.PINS) == main.PINS_SHA, "Wrong candidate")
    require(sum(case.startswith("report-") for case in args.cases) <= 1, "Separate plan diagnostics")
    main.expected()
    return replay.run(args, prepare_extra=prepare, cases=COMMANDS, assess=assess)


if __name__ == "__main__":
    parser = replay.parser(__doc__)
    parser.add_argument("--groups", nargs="+", choices=("A", "C"), required=True)
    parser.add_argument("--cases", nargs="+", choices=("clients", *BASE), required=True)
    parser.add_argument("--engines", nargs="+", choices=paired.ENGINES, default=["chromium"])
    parser.add_argument("--views", nargs="+", choices=("desktop", "touch"), default=["desktop", "touch"])
    sys.exit(run(parser.parse_args()))
