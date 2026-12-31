"""019 INT-003. Keep original foreground failures and distinguish a replaced read from its deadline."""

from batch import require
from receipt_guard_probe import once
import target_019_web_goal as goal
import target_019_web_scroll as scroll


OBSERVE = """
  const passive = pages.slice(pages.indexOf(next()[0])+1).filter(r => !continuation(r))
  const reason = await page.evaluate(() => window.observedAbort)
  const current = await position()
  const restart = next()[1]
  const observations = [
    Math.floor(elapsed ?? -1), reason ?? 0, passive.length, next().length,
    restart ? restart.status() : 0, restart ? Number(valid(restart)) : 0,
    Math.round(before), Math.round(current[0])
  ]
  check('INT019.delivery.' + observations.join('.'),
    observations.every(Number.isSafeInteger), '只记录到达顺序和重读，原检查在后')
"""


def instrument(text, mode):
    require(mode in ("isolated", "visible"), "Unknown visibility")
    if mode == "isolated":
        anchor = "    const send = window.fetch.bind(window)"
        text = once(
            text,
            anchor,
            "    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true })\n"
            + anchor,
        )
        marker = "!document.hidden"
        require(text.count(marker) == 2, "Review visibility guards")
        text = text.replace(marker, "document.visibilityState === 'hidden'")
        text = text.replace("前台长目录", "受控长目录").replace("同一目录前台到期", "同一目录受控到期")
    marker = "() => resolve(performance.now() - start)"
    text = once(
        text,
        marker,
        """() => {
          window.observedAbort = init.signal.reason?.name === 'TimeoutError' ? 1 :
                                  init.signal.reason?.name === 'AbortError' ? 2 : 3
          resolve(performance.now() - start)
        }""",
    )
    check = "  check(\n    'FE13.paging.late',"
    return once(text, check, OBSERVE.replace("INT019.delivery.", f"INT019.delivery.{mode}.") + check)


def launch(mode):
    def prepare(src, scenarios, group):
        scroll.prepare(src, scenarios, group)
        script = src / "scripts/frontend_acceptance/fe13_paging_pair.mjs"
        script.write_text(instrument(script.read_text(), mode))

    return prepare


def verify(mode, row, report):
    if not scroll.verify(mode, row, report):
        return False
    return (
        row["case"] == "clients" or sum(t.startswith(f"INT019.delivery.{mode}.") for t in row["checks"]) == 1
    )


if __name__ == "__main__":
    import sys
    import argparse
    from pathlib import Path
    import replay
    from scripts.build.common import digest

    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("group", choices=["A", "C"])
    cli.add_argument("profile", choices=["isolated", "visible"])
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = cli.parse_args()
    require(digest(goal.PINS) == goal.PINS_SHA, "Wrong 019 source")
    args.pins = goal.PINS
    args.groups = [args.group]
    args.engines = ["chromium"]
    args.views = ["desktop", "touch"]
    args.cases = ["history"]
    args.explain = False
    sys.exit(
        replay.run(
            args,
            prepare_extra=launch(args.profile),
            assess=lambda row, report: verify(args.profile, row, report),
        )
    )
