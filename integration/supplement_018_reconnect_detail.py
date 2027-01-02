"""INT-022 control. Refuse exactly the first H079 after the trusted card detail click."""

from goal_flows import replace_once
import replay
import supplement_018_reconnect as probe


ABORT = """
    if (label === 'same') {
      let stopped = false
      await page.route(base + '/status', async route => {
        const detail = await page.evaluate(() => window.readReconnect()?.opens)
        if (!stopped && detail === 1 && route.request().method() === 'GET') {
          stopped = true
          return route.abort('failed')
        }
        return route.fallback()
      })
    }
"""


def prepare(src, scenarios, group):
    probe.prepare(src, scenarios, group)
    path = src / "scripts/frontend_acceptance/draft_pair.mjs"
    anchor = "    step = 'details'"
    path.write_text(replace_once(path.read_text(), anchor, ABORT + anchor))


def assess(row, _):
    return row["case"] == "clients"


if __name__ == "__main__":
    args = replay.parser(__doc__).parse_args()
    probe.fixed(args.pins)
    args.cases = ["draft"]
    args.groups = ["B"]
    args.engines = ["chromium"]
    args.views = ["touch"]
    raise SystemExit(replay.run(args, prepare_extra=prepare, assess=assess))
