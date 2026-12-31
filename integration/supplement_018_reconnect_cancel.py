"""Classify aborted reads in B and D touch drafts without altering signal state or timing gates."""

from pathlib import Path

from batch import require
from goal_flows import replace_once
import replay
from scripts.build.common import digest
import supplement_018_goal_cancel as goal
import supplement_018_reconnect as probe

SOURCE = "9ca95a33ac491c85ae26ce7eadce848f705cafa20468e8b90327689a8cad5abb"
ENGINES = {"B": ["firefox", "webkit"], "D": ["chromium"]}
MEASURE = """
  const observed = await page.evaluate(ids => window.observeGoal(ids), [target.id])
  for (const [path, route] of [['credentials','H056'], ['threads','H080'], ['reading','H102']]) {
    const signals = observed.filter(e => e.target === 0 && e.path === path)
    const native = [...requests.values()].filter(e => e.target === target.id && e.path === path)
    const number = (items, key, value) => items.filter(e => e[key] === value).length
    const counts = [signals.length, native.length,
      ...[-1, 1, 2].map(v => number(signals, 'cancelled', v)),
      ...[0, 1, 2, 3].map(v => number(native, 'done', v))]
    check('INT.cancel.' + route + '.' + counts.join('.'),
      signals.length > 0 && native.length > 0 && counts.every(Number.isSafeInteger),
      '按目标和接口计数信号和网络。未提供可用信号、主动中断、其他信号、未结束、完成、浏览器中止、其他失败')
    for (const e of signals.filter(e => e.cancelled > 0)) {
      const phases = [e.cancelled, e.reconnect, e.details, e.reconnectAtCancel, e.detailsAtCancel]
      check('INT.stages.' + route + '.' + phases.join('.'), phases.every(Number.isSafeInteger),
        '中断类别，发起和中断时的 H075、H079 累计次数')
    }
  }
"""


def observe(source):
    require(digest(Path(goal.__file__)) == SOURCE, "Changed observer")
    script = goal.OBSERVE
    for old, new in (
        ("(threads|pending)", r"(threads|credentials|threads\/[^/]+\/reading)"),
        ("path: match[2]", "path: match[2].endsWith('/reading') ? 'reading' : match[2]"),
    ):
        require(script.count(old) == 2, "Unknown route observer")
        script = script.replace(old, new)
    script = replace_once(script, "endsWith('/details')", "endsWith('/status')")
    script = replace_once(
        script,
        "r.failure()?.errorText === 'net::ERR_ABORTED'",
        """[
        'net::ERR_ABORTED','NS_BINDING_ABORTED','Load cancelled','The operation was cancelled.'
      ].includes(r.failure()?.errorText)""",
    )
    source = replace_once(source, "  await page.goto(origin)", script + "  await page.goto(origin)")
    return replace_once(source, "\n}\nawait pair(", "\n" + MEASURE + "}\nawait pair(")


def prepare(src, scenarios, group):
    probe.prepare(src, scenarios, group)
    path = src / "scripts/frontend_acceptance/draft_pair.mjs"
    path.write_text(observe(path.read_text()))


def assess(row, report):
    if row["case"] == "clients":
        return True
    counts = [k.split(".")[2] for k in row["checks"] if k.startswith("INT.cancel.")]
    return counts == ["H056", "H080", "H102"] and probe.assess(row, report)


if __name__ == "__main__":
    cli = replay.parser(__doc__)
    cli.add_argument("group", choices=tuple(ENGINES))
    args = cli.parse_args()
    probe.fixed(args.pins)
    args.cases = ["draft"]
    args.groups = [args.group]
    args.engines = ENGINES[args.group]
    args.views = ["touch"]
    raise SystemExit(replay.run(args, prepare_extra=prepare, assess=assess))
