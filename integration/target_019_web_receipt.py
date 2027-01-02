"""Replay the same four-digit H088 usages with exact, locale-aware visible text."""

from pathlib import Path

from batch import require
from candidate_controls import bound
from receipt_guard_probe import once
from scripts.build.common import digest
import target_019_web_goal as goal


def localize(text):
    marker = "    await exact(view, String(fresh.tokensUsed)).waitFor()"
    text = once(
        text,
        marker,
        """    const display = await page.evaluate(value => value.toLocaleString(),fresh.tokensUsed)
    await exact(view, display).waitFor()
    check('INT019.localized.' + submitted + '.' + mode,
      Number.isInteger(fresh.tokensUsed) && fresh.tokensUsed >= 2000 &&
      display !== String(fresh.tokensUsed) &&
      (await view.locator('.progress-body dd').first().innerText()) === display,
      '同一读数按浏览器区域设置逐字比较，另核实裸数字确实不同')""",
    )
    return once(text, ".innerText()) === String(fresh.tokensUsed)", ".innerText()) === display")


def prepare(src, scenarios, group):
    require(
        digest(Path(goal.__file__)) == "0bd067f3ed32951f68ce6881e0f30300e8fb2558b0d23f1bb8662b6b391ab6cb",
        "Changed original goal input",
    )
    goal.prepare(src, scenarios, group)
    script = src / "scripts/frontend_acceptance/goal_receipt_pair.mjs"
    script.write_text(localize(script.read_text()))


def verify(profile, row, report):
    if not goal.verify(profile, row, report):
        return False
    return row["case"] == "clients" or [
        tag for tag in row["checks"] if tag.startswith("INT019.localized.")
    ] == [f"INT019.localized.{i}.{m}" for i in (3, 5) for m in ("manual", "quiet")]


if __name__ == "__main__":
    main = bound(goal.main, PROFILES={"localized": ["goal-receipt"]}, prepare=prepare, verify=verify)
    raise SystemExit(main())
