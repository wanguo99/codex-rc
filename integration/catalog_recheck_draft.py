"""INT-022. Disambiguate taps and late status replies without inserting waits between the original actions."""

import sys

from batch import require
from catalog_recheck import FIXTURES
from goal_flows import replace_once
import replay
from scripts.build.common import digest

# Timing control: no additional browser call between opening connection
# management and returning its verified preference, even on the successful path.
OBSERVER = """
  await page.addInitScript(() => {
    const active = []
    const code = button => {
      if (!button) return 0
      if (button.getAttribute('aria-label') === '关闭连接详情') return 2
      if (button.getAttribute('aria-label') === '关闭管理面板') return 3
      return button.textContent.trim() === '详情' ? 1 : 0
    }
    for (const type of ['pointerdown', 'click']) document.addEventListener(type, event => {
      const tag = code(event.target.closest?.('button'))
      if (tag) active.push([tag, Number(type === 'click'), Number(event.isTrusted)])
    }, true)
    window.observeDetail = () => {
      function visibleControl(label) {
        const button = document.querySelector('button[aria-label="' + label + '"]')
        if (!button) return [0,0,0]
        const rect = button.getBoundingClientRect()
        const hit = document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2)
        return [1, Number(button.disabled || !!button.closest('[inert]')), Number(button.contains(hit))]
      }
      return { active, details: visibleControl('关闭连接详情'), panel: visibleControl('关闭管理面板') }
    }
  })
"""
START = """
    let step = 'opening'
    const states = []
    const watch = r => { if (r.url() === base + '/status') states.push(r) }
    page.on('request', watch)
    let beforeClick = 0, correlated = false
    try {
"""
END = """
    } finally {
      page.off('request', watch)
      const { active, details, panel } = await page.evaluate(() => window.observeDetail())
      const counters = {
        before: beforeClick, after: states.length - beforeClick, matched: Number(correlated),
        details: details.join(''), panel: panel.join(''),
        sent: writes.filter(url => url.endsWith('/messages')).length,
      }
      for (const [field, value] of Object.entries(counters)) {
        check('INT.tap.' + label + '.' + step + '.' + field + '.' + value, /^[0-9]+$/.test(String(value)),
          '操作阶段及请求计数')
      }
      for (const [code, click, trusted] of active) {
        check('INT.tap.' + label + '.event.' + code + click + trusted, true, '本页累计触点、点击和可信标记')
      }
    }
"""
STEPS = (
    ("  await page.goto(origin)", OBSERVER + "\n  await page.goto(origin)"),
    ("  async function reconnect(epoch, label) {", "  async function reconnect(epoch, label) {" + START),
    (
        "    const [after] = await Promise.all([",
        """    step = 'details'
    beforeClick = states.length
    const [after] = await Promise.all([""",
    ),
    (
        "    const latest = await after.json()",
        """    correlated = states.slice(beforeClick).includes(after.request())
    step = 'closeDetails'
    const latest = await after.json()""",
    ),
    (
        "    await activate(button(panel, '关闭管理面板'))",
        """    step = 'closePanel'
    await activate(button(panel, '关闭管理面板'))
    step = 'settings'""",
    ),
    (
        "    return verified",
        """    check('INT.tap.' + label + '.target', correlated && after.ok() && after.request().method() === 'GET',
      '仅接受当前操作窗口内请求的成功回执')
    step = 'done'
    return verified"""
        + END,
    ),
)


def install(src, scenarios, group):
    require(
        group in ("B", "D") and scenarios == ["clients", "draft"] and not (src / ".git").exists(),
        "Use the private replay",
    )
    name, pinned, _ = FIXTURES["draft"]
    path = src / "scripts/frontend_acceptance" / name
    require(digest(path) == pinned, "Review changed draft fixture")
    code = path.read_text()
    for marker, extra in STEPS:
        code = replace_once(code, marker, extra)
    path.write_text(code)


def assess(row, _):
    if row["case"] == "clients":
        return True
    checks = row["checks"]
    if not {"FE6.2.noReplay", "FE3.account.scope", "W15-104.once", "W15-108.saved"} <= set(checks):
        return False
    for index, label in enumerate(("same", "changed"), start=1):
        prefix = "INT.tap." + label
        if prefix + ".target" not in checks or prefix + ".done.sent.0" not in checks:
            return False
        clicks = [c.split(".")[-1] for c in checks if c.startswith(prefix + ".event.") and c[-2] == "1"]
        if clicks != ["111", "211", "311"] * index:
            return False
    return True


def run(args):
    args.cases, args.views, args.engines = ["draft"], ["touch"], ["chromium"]
    return replay.run(args, prepare_extra=install, assess=assess)


if __name__ == "__main__":
    parser = replay.parser(__doc__)
    parser.add_argument("--groups", nargs="+", choices=("B", "D"), default=["B"])
    sys.exit(run(parser.parse_args()))
