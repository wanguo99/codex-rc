"""D only. Observe interrupted directory and pending reads on unchanged 018 assets."""

import re

from batch import require
from goal_flows import replace_once
import replay
from scripts.build.common import digest
import supplement_018_goal as dual
import supplement_018_goal_identity as identity

CASES = {"observe-details": dual.CASES["scope-details"], "observe-identity": "goal_identity_pair"}
OBSERVE = r"""  // No delays, additional requests, response clones or altered signal state.
  // Pass the native fetch Promise straight through to the caller.
  await page.addInitScript(() => {
    const entries = []
    let details = 0, reconnect = 0
    const send = window.fetch
    window.fetch = function (path, opts) {
      const url = new URL(path, location.href)
      if (url.origin === location.origin) {
        if (opts?.method === 'POST' && url.pathname.endsWith('/reconnect')) reconnect++
        if (opts?.method === 'GET' && url.pathname.endsWith('/details')) details++
        const match = /^\/api\/v2\/targets\/([^/]+)\/(threads|pending)$/.exec(url.pathname)
        if (opts?.method === 'GET' && match) {
          const entry = { target: decodeURIComponent(match[1]), path: match[2],
            details, reconnect, cancelled: 0 }
          entries.push(entry)
          const s = opts.signal
          if (!s || s.aborted) entry.cancelled = -1
          else s.addEventListener('abort', () => {
            entry.cancelled = s.reason?.name === 'AbortError' ? 1 : 2
            entry.detailsAtCancel = details
            entry.reconnectAtCancel = reconnect
          }, {once:true})
        }
      }
      return Reflect.apply(send, this, arguments)
    }
    window.observeGoal = targets => entries.map(({target, ...e}) => ({
      ...e, target: targets.indexOf(target)
    }))
  })
  const requests = new Map()
  page.on('request', r => {
    const url = new URL(r.url())
    if (url.origin !== origin || r.method() !== 'GET') return
    const match = /^\/api\/v2\/targets\/([^/]+)\/(threads|pending)$/.exec(url.pathname)
    if (match) requests.set(r, {target: decodeURIComponent(match[1]), path: match[2],
      headers: 0, done: 0})
  })
  page.on('response', res => {
    const record = requests.get(res.request())
    if (record) record.headers = res.status()
  })
  page.on('requestfinished', r => {
    const record = requests.get(r)
    if (record) record.done = 1
  })
  page.on('requestfailed', r => {
    const record = requests.get(r)
    if (record) record.done = r.failure()?.errorText === 'net::ERR_ABORTED' ? 2 : 3
  })
"""

MEASURE = """  // Compare cancellations per target/route, without guessing
  // which same-address response was last. Report partial observations.
  const selections = targets.map(t => t.target)
  const observed = await page.evaluate(ids => window.observeGoal(ids), selections)
  for (const [target, label] of ['alpha', 'beta'].entries()) {
    for (const [path, route] of [['threads','H080'], ['pending','H070']]) {
      const signals = observed.filter(e => e.target === target && e.path === path)
      const native = [...requests.values()].filter(e => e.target === selections[target] && e.path === path)
      const cancelled = signals.filter(e => e.cancelled === 1)
      const aborted = native.filter(e => e.done === 2)
      const other = native.filter(e => e.done === 3)
      const counts = [signals.length, native.length, cancelled.length, aborted.length, other.length,
        aborted.length === 1 ? aborted[0].headers : 0, native.filter(e => !e.done).length]
      check('INT.observe.' + label + '.' + route + '.' + counts.join('.'),
        signals.length > 0 && native.length > 0 && signals.every(e => e.cancelled >= 0),
        '按目标和路由分别计数请求信号、网络请求、主动取消、浏览器中止、其他失败、唯一中止的响应头状态和未结束请求')
      for (const e of signals.filter(e => e.cancelled > 0)) {
        const stages = [e.cancelled, e.reconnect, e.details, e.reconnectAtCancel, e.detailsAtCancel]
        check('INT.phase.' + label + '.' + route + '.' + stages.join('.'),
          stages.every(n => Number.isInteger(n) && n >= 0 && n <= 10),
          '信号原因、发起和取消时的重接与详情读取计数')
      }
    }
  }
"""


def observe(text):
    text = replace_once(text, "  await page.goto(origin)", OBSERVE + "  await page.goto(origin)")
    return replace_once(text, "\n}\n\nawait pair(", "\n" + MEASURE + "}\n\nawait pair(")


def prepare(src, scenarios, group):
    require(group == "D" and set(scenarios) == {"clients", *CASES}, "Separate D diagnostics only")
    dual.prepare(src, ["clients", "scope-details"], group)
    folder = src / "scripts/frontend_acceptance"
    require(digest(folder / "fe13_account_change_pair.py") == identity.SOURCE, "Unknown identity fixture")
    python = folder / (dual.DRIVER + ".py")
    page = python.with_suffix(".mjs")
    with (folder / "goal_identity_pair.py").open("x") as result:
        result.write(
            replace_once(identity.service(python.read_text()), dual.DRIVER + ".mjs", "goal_identity_pair.mjs")
        )
    with (folder / "goal_identity_pair.mjs").open("x") as result:
        result.write(observe(identity.browser(page.read_text())))
    page.write_text(observe(page.read_text()))


def assess(row, report):
    if row["case"] == "clients":
        return True
    test = identity.assess if row["case"] == "observe-identity" else dual.assess
    counts = [k for k in row["checks"] if k.startswith("INT.observe.")]
    return (
        row["case"] in CASES
        and row["group"] == "D"
        and test(dict(row, case=row["case"].replace("observe-", "scope-")), report)
        and len(counts) == 4
        and all(re.fullmatch(r"INT\.observe\.(alpha|beta)\.H0[78]0(\.\d+){7}", key) for key in counts)
        and {key.split(".")[2] + key.split(".")[3] for key in counts}
        == {"alphaH080", "alphaH070", "betaH080", "betaH070"}
    )


def main():
    args = replay.parser(__doc__).parse_args()
    args.groups, args.views, args.engines, args.cases = ["D"], ["desktop"], ["chromium"], list(CASES)
    dual.fixed(args.pins)
    return replay.run(args, cases=CASES, prepare_extra=prepare, assess=assess)


if __name__ == "__main__":
    raise SystemExit(main())
