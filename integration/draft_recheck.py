"""INT-052. Keep both original retry checks and measure every condition before either can abort."""

import sys

from batch import require
from candidate_controls import bound
import paired
import replay
from scripts.build.common import digest

CASES = {
    "notice-" + key: "draft_notice_pair --case " + key
    for key in ("retry", "switch", "late-error", "late-success")
}
FIXTURE = "83d64118118f410ff00c24a6bc275badb706f21ac17bcbd1bbbf1a58ab3b815d"
MARK = "  const cleared = !(await alert.count())"
OBSERVE = """
  const fields = { inList, visible, accessible, shown, safe, clean, cleared }
  for (const [name,value] of Object.entries(fields)) {
    check('INT.notice.' + name + '.' + Number(value),
      typeof value === 'boolean' || Number.isSafeInteger(value), '受控恢复观察，保留后续原断言')
  }
"""


def install(src, scenarios, group):
    require(group in "AB" and set(scenarios) <= {"clients", *CASES}, "Use the reference service")
    path = src / "scripts/frontend_acceptance/draft_notice_pair.mjs"
    require(digest(path) == FIXTURE, "Review changed draft fixture")
    code = path.read_text()
    require(code.count(MARK) == 1, "Missing observation point")
    path.write_text(code.replace(MARK, MARK + OBSERVE))


def assess(row, report):
    checks = set(row["checks"])
    if row["case"] == "clients":
        return True
    required = {"W15-104.retry", "FE3.account.scope"}
    if row["case"].startswith("notice-late-"):
        return required | {"W15-105"} <= checks
    return required | {"W15-106", "FE6.draft.clear", "FE6.draft.retry"} <= checks


def run(args):
    return replay.run(args, cases=CASES, prepare_extra=install, assess=assess)


if __name__ == "__main__":
    sys.exit(bound(paired.cli, CASES=CASES, run=run)())
