"""019 INT-028. Contrast a non-writing preflight warning with a genuine rejected goal receipt."""

import argparse
from pathlib import Path

from batch import require
from receipt_guard_probe import once
import replay
from scripts.build.common import digest
from target_019_web import PINS, PINS_SHA
from target_019_web_pair import verify as original

FIXTURES = {
    "goal_usage_pair.mjs": "b0400e2c152747575956c5aaeebcea53003745225c3c155588a34ecd04b942eb",
    "goal_usage_pair.py": "6d86a06fcc761d5783d79b55ae26ca7f83992ff071cc0c2836951183c77396f4",
    "goal_receipt_pair.mjs": "320b2b648ffce2bbf7e4fb1b931ac9183932bfbda3821280f614ddd5506846c1",
    "goal_receipt_pair.py": "89b15b0d27edf7a76644014f27729d0f30c9e1b6c6eedb5e0a739267d67c23c6",
}
PROFILES = {"manual": ["goal-usage"], "scope": ["goal-usage", "goal-receipt"]}

# The legacy manual-clear assertion runs independently on the original input.
# Record the visible postcondition after a distinct usage value, keeping the 403 and zero writes.
PREFLIGHT = """
  const last = await manual.json()
  await exact(view, '93').waitFor()
  const retained = await error.isVisible()
  check(
    retained ? 'INT019.preflight.visible' : 'INT019.preflight.cleared',
    manual.ok() && count === 4 && last.targetId === target && last.threadId === id && last.epoch === epoch &&
    last.goal.goal.tokensUsed === 93 && last.goal.goal.revision === data.goal.goal.revision &&
    last.goal.goal.updatedAt === data.goal.goal.updatedAt && (await usage.innerText()) === '93' &&
    (retained || !(await error.count())) && !ids.length,
    '同目标版本手动读到 93，记录预检警告是否仍在。未提交操作',
  )"""

# These two probes make no new write. The original six explicit intents and two native mutations remain checked.
REJECTION = """
  async function recheck(mode, prior, message, submitted) {
    const [response] = await Promise.all([
      page.waitForResponse(detail),
      mode === 'manual' ? click('刷新') :
        page.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-restored'))),
    ])
    const fresh = await current(response)
    await exact(view, String(fresh.tokensUsed)).waitFor()
    check(
      'INT019.rejected.' + submitted + '.' + mode,
      fresh.revision === prior.revision && fresh.updatedAt === prior.updatedAt &&
      fresh.tokensUsed > prior.tokensUsed && (await view.locator('.progress-body dd').first().innerText()) === String(fresh.tokensUsed) &&
      (await alert.filter({hasText: message}).isVisible()) && ids.length === submitted,
      '同修订重新读到更高用量，保留真实拒绝结果，操作数量未变',
    )
    return fresh
  }
  const manualResume = await recheck('manual', latest, '目标操作未执行', 3)
  await recheck('quiet', manualResume, '目标操作未执行', 3)
"""
SAVE = """
  const manualSave = await recheck('manual', refused, '目标未保存', 5)
  await recheck('quiet', manualSave, '目标未保存', 5)
"""


def prepare(src, scenarios, group):
    root = src / "scripts/frontend_acceptance"
    for file, expected in FIXTURES.items():
        require(digest(root / file) == expected, "Changed goal fixture")
    if "goal-receipt" not in scenarios:
        return
    py = root / "goal_usage_pair.py"
    body = once(py.read_text(), "57 if count == 3 else 81", "57 if count == 3 else 81 if count == 4 else 93")
    py.write_text(once(body, 'self.goal["tokensUsed"] == 81', 'self.goal["tokensUsed"] == 93'))
    js = root / "goal_usage_pair.mjs"
    source = js.read_text()
    old = source[source.index("  await error.waitFor({ state: 'detached' })") : source.rindex("\n})")]
    js.write_text(once(source, old, PREFLIGHT))
    py = root / "goal_receipt_pair.py"
    marker = "            self.verified += 1"
    py.write_text(
        once(
            py.read_text(),
            marker,
            marker + '\n            self.goal = {**self.goal, "tokensUsed": 2000 + self.verified}',
        )
    )
    js = root / "goal_receipt_pair.mjs"
    text = js.read_text()
    for marker, addition in [
        ("  await click('重新制定目标')", REJECTION),
        ("  await click('暂停目标')", SAVE),
    ]:
        text = once(text, marker, addition + marker)
    js.write_text(text)


def verify(profile, row, report):
    case = row["case"]
    if case == "clients" or profile == "manual":
        return original("read", row, report)
    labels = row["checks"]
    if case == "goal-usage":
        retained = [k for k in labels if k.startswith("INT019.preflight.")]
        return {"FE8.usage.wait", "FE8.usage.hidden", "W19-700", "W19-700.action", "FE8.intents"}.issubset(
            labels
        ) and retained in (["INT019.preflight.visible"], ["INT019.preflight.cleared"])
    require(case == "goal-receipt", "Unexpected goal input")
    return {
        "FE8.goal.resume.rejected",
        "FE8.goal.edit.rejected",
        "W19-299",
        "W19-301",
        "W19-581",
        "W19-582",
        "W19-312",
        "FE8.intents",
    }.issubset(labels) and [i for i in labels if i.startswith("INT019.rejected.")] == [
        f"INT019.rejected.{n}.{m}" for n in (3, 5) for m in ("manual", "quiet")
    ]


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("group", choices=list("ABCD"))
    cli.add_argument("profile", choices=PROFILES)
    cli.add_argument("--views", nargs="+", choices=("desktop", "touch"), default=["desktop", "touch"])
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = cli.parse_args()
    require(digest(PINS) == PINS_SHA, "Wrong 019 pins")
    args.pins = PINS
    args.groups = [args.group]
    args.engines = ["chromium"]
    args.cases = PROFILES[args.profile]
    args.explain = False

    def assess(row, report):
        return verify(args.profile, row, report)

    return replay.run(args, prepare_extra=prepare, assess=assess)


if __name__ == "__main__":
    raise SystemExit(main())
