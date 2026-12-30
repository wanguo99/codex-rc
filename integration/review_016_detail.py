"""Observe each conjunct before the original FE13.guard.restored assertion."""

import sys

from batch import require
from candidate_controls import bound
import paired
import review_016 as original

BEFORE = """  check(
    'FE13.guard.restored',"""
# Keep the unmodified assertion as the next step. Only record positive predicates
# and the presence/absence of the exact same synthetic denial.
EXTRA = """  check('INT.guard.pending',await pending(page,a),'原操作仍在未决列表')
  check('INT.guard.draft',await draft(),'保留独立草稿')
  check('INT.guard.disabled',await sendButton.isDisabled(),'未决时不能发送')
  check('INT.guard.review',await review.isVisible(),'核对上次操作的入口仍可见')
  check('INT.guard.single',(await card.count())===1,'原操作只显示一次')
  check('INT.guard.ready',await refresh.isEnabled(),'可以再次核对')
  check('INT.guard.quiet',quiet(),'只发一次，未核销')
  const denialCount=await denial.count()
  check(denialCount===1?'INT.guard.stale':'INT.guard.cleared',denialCount===0 || denialCount===1,'原拒绝提示数量')
"""
DETAIL = ["INT.guard." + k for k in "pending draft disabled review single ready quiet".split()]


def fixture(name, data, group):
    raw = original.fixture(name, data, group)
    if name == original.ENTRY + ".mjs":
        return original.change(raw.decode(), BEFORE, EXTRA + BEFORE).encode()
    return raw


def verify_result(row):
    if row["case"] == "reconcile":
        seen = [s for s in row["checks"] if s.startswith("INT.guard.")]
        require(
            seen[:-1] == DETAIL
            and seen[-1] in ("INT.guard.stale", "INT.guard.cleared")
            or not row["passed"]
            and seen == DETAIL[: len(seen)],
            "Wrong split checkpoints",
        )
        if row["passed"]:
            require(seen[-1] == "INT.guard.cleared", "Transient recovery")
    return original.verify_result(row)


def run(args):
    prep = bound(original.prepare, fixture=fixture)
    probe = bound(original.probe, verify_result=verify_result)
    return bound(original.run, prepare=prep, probe=probe)(args)


if __name__ == "__main__":
    sys.exit(bound(paired.cli, CASES=original.CASES, run=run)())
