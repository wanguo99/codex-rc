"""Real 60 second read-only check before the first checklist in a new turn."""

from hashlib import sha256
import os
from pathlib import Path

from fe11_report_pair import ReportTarget
from plan_generation_pair import ACTIVE_SEQUENCE
from single_target import run_single


class FirstReport(ReportTarget):
    def __init__(self, root):
        super().__init__(root, legacy_rust=False, profile="strict")
        self.active_sequence = ACTIVE_SEQUENCE

    def verify(self, mode):
        assert self.running and self.turn == "synthetic-2"
        self.verify_sent(["plan", "plan", "default"])


BROWSER = """
  await timeout(beforeStart, started, 3)
  const current = await read('plan', () => signal('steps'))
  await exact(plan, '已完成 0 / 1').waitFor()
  await ready()
  check(
    'W19-105.afterTimeout',
    current.thread.activeTurnId === 'synthetic-2' &&
      current.plan?.turnId === 'synthetic-2' &&
      current.plan.steps.length === 1 &&
      current.thread.proposalRevision === prior &&
      current.thread.planReportId &&
      current.thread.planReportId !== beforeStart.thread.planReportId &&
      !(await submitted.count()) &&
      count() === 3 &&
      (await draft.inputValue()) === text,
    '超时后同一活动轮晚到首次阶段清单，保留方案修订和本地草稿，没有再次发送',
  )
"""


def browser():
    # Keep both existing scripts intact. Only the first request sequence is shared.
    source = Path(__file__).with_name("fe11_report_pair.mjs").read_bytes()
    assert sha256(source).hexdigest() == "96d0feb46f421168cd394c28f06019dd3537c477383753f3e5502ea05fc9c989"
    before, rest = source.decode().split("  const first = await read('plan', () => signal('steps'))")
    _, wait = rest.split("  async function timeout(")
    before = before.replace("  let prior\n", "  let prior, beforeStart\n").replace(
        "    prior = p.revision", "    beforeStart = result\n    prior = p.revision"
    )
    wait = wait.replace(
        "    assert.deepEqual(last.plan, previous.plan)",
        """    assert.equal(last.thread.activeTurnId, 'synthetic-2')
    assert.equal(last.thread.status, 'active')
    assert.equal(refreshedAfterWait.request().method(), 'GET')
    assert.equal(refreshedAfterWait.request().headers()['x-rc-device'], deviceId)
    assert.deepEqual(last.plan, previous.plan)""",
    )
    return before + BROWSER + "  async function timeout(" + wait


if __name__ == "__main__":
    if not __debug__ or os.geteuid() == 0 or Path(__file__).parent.name != "frontend_acceptance":
        raise SystemExit("Use paired.py")
    os.environ["RC_FE13_PLAN"] = "current"
    os.environ["RC_FE11_PROFILE"] = "strict"
    output = Path(__file__).with_suffix(".mjs")
    content = browser()
    if not output.exists():
        with output.open("x") as file:
            file.write(content)
    assert output.read_text() == content
    run_single(FirstReport, output.name, __doc__)
