"""Complement the 018 P1 replay with opposite event orders in extracted test fixtures only."""

import sys

from batch import require
from goal_flows import replace_once
import paired
import priority_018 as main
import replay
from scripts.build.common import digest

SCRIPTS = {
    "fe11_report_pair.py": "87f44f5215cdc1fb6d0882a783ccb833896f95d359dac454e85fb53a644df063",
    "fe11_report_pair.mjs": "96d0feb46f421168cd394c28f06019dd3537c477383753f3e5502ea05fc9c989",
    "plan_fixture.mjs": "16411f9d7c2195d8c933a5a511344a4a5d84ee09975df203b78edd59453dd846",
    "receipt_targets_pair.mjs": "3b15068f99dc35da11cc58eaa6509b070399f01df2b4812c71d6df2ac2b7d979",
    "receipt_parallel_pair.mjs": "cdf0006fc2d3f19754207fc82579dad4c558fbad3b162b6d3cb82f8661d98cb8",
    "plan_clarification_pair.mjs": "946ba436872c5637728238ddc3d3fcd8e3d4241ec40481fb41b54cf83897b463",
    "interaction_coalesced_pair.mjs": "5ee94c267292aab9cf913cb5b62a9e3839a44ca8bb2a2a68ad8c4b69bc1853d8",
}
ORIGINAL = {
    "early-current": "early-end",
    "hold-beta-same": "receipts",
    "hold-beta-distinct": main.DISTINCT,
    "receipt-first-start": "task-views-start",
    "receipt-first-steer": "task-views-steer",
    "hold-detail": "coalesced",
}
COMMANDS = {key: paired.CASES[base] for key, base in ORIGINAL.items()}


def expect(case):
    if case == "early-current":
        return (
            "W19-772.proposal",
            "W19-773.revision",
            "W19-349.report",
            "INT001.sameTurn",
            "FE3.account.scope",
        )
    base = ORIGINAL.get(case, case)
    if case == "hold-detail":
        return tuple(tag.replace("FE7-coalesced-", "INT002-detail-") for tag in main.expected()[base])
    return tuple("INT034.receiptFirst" if tag == "FE8.early.before" else tag for tag in main.expected()[base])


def same_turn(script):
    """Run exactly the old four sends and require the interface to stay locked on the same turn."""
    script = replace_once(
        script,
        """      await ended.waitFor()
      await ready()
      const post = requests.slice(requests.indexOf(r.request()) + 1).find((q) => q.url() === control)
      const after = await (await post.response()).json()""",
        """      await submitted.waitFor()
      assert.ok((await request.isDisabled()) && !(await ended.count()))
      const post = requests.slice(requests.indexOf(r.request()) + 1).find((q) => q.url() === control)
        ?? await page.waitForRequest(control)
      const next = await post.response()
      assert.ok(next.ok() && post.method() === 'GET' && post.headers()['x-rc-device'] === deviceId)
      const after = await next.json()""",
    )
    script = replace_once(
        script,
        """      await ready()
      check(
        'W19-356.earlyEnd.gap',""",
        """      await submitted.waitFor()
      check(
        'INT001.sameTurn',""",
    )
    script = replace_once(
        script,
        """          (await ended.isVisible()) &&
          (await request.isEnabled()) &&""",
        """          !(await ended.count()) &&
          (await request.isDisabled()) &&
          (await regenerate.isDisabled()) &&""",
    )
    return replace_once(
        script,
        "主线缺陷复现。追加回执已确认，控制和计划重读仍为同一活跃轮，界面却报本轮结束并已解锁",
        "同轮追加确认后，控制与手工刷新仍是原活跃轮，未收到新上报，继续等待且保留草稿",
    )


def receipt_first(script):
    """Deliver the real message response before signalling the original clarification."""
    start = script.index("  check(\n    'FE8.early.before'")
    stop = script.index("  await wait(800)", start)
    script = replace_once(
        script,
        script[start:stop],
        """  const after = (await post.json()).thread
  assert.ok(catalog.ok() && after.lastAgentVersion && after.lastAgentVersion !== before.lastAgentVersion)
""",
    )
    return replace_once(
        script,
        "  const [catalog] = await Promise.all([",
        """  const [delivered, live] = await Promise.all([
    page.waitForResponse(messages),
    page.waitForResponse(control),
    release.resolve(),
  ])
  const inFlight = await live.json()
  await hint.waitFor()
  check(
    'INT034.receiptFirst',
    (first.thread.activeTurnId ?? null) === (running ? turn : null) &&
      before.id === raw &&
      (before.activeTurnId ?? null) === (running ? turn : null) &&
      before.collaborationMode === 'default' &&
      receipt.state === 'confirmed' &&
      receipt.action === 'message' &&
      receipt.operationId === operationId &&
      delivered.ok() && live.ok() &&
      inFlight.targetId === first.targetId &&
      inFlight.epoch === epoch &&
      inFlight.thread.id === raw &&
      inFlight.thread.activeTurnId === turn &&
      inFlight.thread.status === 'active' &&
      (await request.isDisabled()) &&
      (await draft.inputValue()) === prompt &&
      count() === 1,
    '回执先到，控制仍为目标活跃轮，保留输入与等待，尚未触发澄清',
  )
  const [post, catalog] = await Promise.all([
  page.waitForResponse(async r => {
    if (r.url() !== control || !r.ok() || r.request().method() !== 'GET' ||
        r.request().headers()['x-rc-device'] !== deviceId) return false
    const data = await r.json()
    return data.targetId === first.targetId && data.epoch === epoch &&
      data.thread.id === raw && data.thread.status === 'idle' && !data.thread.activeTurnId
  }, { timeout: 18000 }),""",
    )


def hold_detail(script):
    """Deliver the genuine empty index first. Delay empty details through the newer WSS revision."""
    begin = script.index("          )\n            state.emptyDetails++")
    end = script.index("        return response", begin)
    script = replace_once(
        script,
        script[begin:end],
        """          ) {
            state.emptyDetails++
            state.held++
            await wait
            state.returned++
          }
        } else if (data.complete && !data.items.length) {
          state.revision = Math.max(state.revision, data.revision)
        }
""",
    )
    script = replace_once(
        script,
        "  await header(p).waitFor()",
        """  await completeIndex(p, v => !v.items.length && v.revision >= held.revision)
  await p.dot.waitFor({ state: 'detached' })""",
    )
    return (
        script.replace("FE7-coalesced-", "INT002-detail-")
        .replace(
            "双方仍保留旧键入口，真实空 H070 在页内暂缓消费，双方已收空 H091 并撤下旧题",
            "空 H091 在页内暂缓消费，双方已收空 H070 并撤下旧题",
        )
        .replace("旧空索引", "旧空详情")
    )


def prepare(src, cases, group):
    folder = src / "scripts/frontend_acceptance"
    require(all(digest(folder / p) == v for p, v in SCRIPTS.items()), "Changed P1 fixtures")
    if "early-current" in cases:
        require(group == "A", "The four-send control belongs to A only")
        plan = folder / "fe11_report_pair.mjs"
        plan.write_text(same_turn(plan.read_text()))
    if any(key.startswith("receipt-first-") for key in cases):
        plan = folder / "plan_clarification_pair.mjs"
        plan.write_text(receipt_first(plan.read_text()))
    if "hold-detail" in cases:
        fixture = folder / "interaction_coalesced_pair.mjs"
        fixture.write_text(hold_detail(fixture.read_text()))
    if any(key.startswith("hold-beta-") for key in cases):
        targets = folder / "receipt_targets_pair.mjs"
        targets.write_text(
            replace_once(
                targets.read_text(),
                "for (const label of ['alpha', 'beta'])",
                "for (const label of ['beta', 'alpha'])",
            )
        )
        # Keep the first peer on hold. Swap the observer's local labels and descriptions too.
        probe = folder / "receipt_parallel_pair.mjs"
        probe.write_text(
            probe.read_text()
            .replace("alpha", "__first__")
            .replace("beta", "alpha")
            .replace("__first__", "beta")
        )


def assess(row, report):
    view = "touch" if row["view"] == "touch" else "mouse"
    return bool(
        row["passed"]
        and tuple(row["checks"]) == expect(row["case"])
        and any(check.get("input") == view for check in report["checks"])
    )


def run(args):
    require(digest(args.pins) == digest(main.PINS) == main.PINS_SHA, "Wrong candidate")
    require(set(args.groups) <= {"A", "C"} and set(args.cases) <= ORIGINAL.keys(), "Wrong input")
    require("early-current" not in args.cases or args.groups == ["A"], "Use A for early-current")
    main.expected()
    return replay.run(args, prepare_extra=prepare, cases=COMMANDS, assess=assess)


if __name__ == "__main__":
    parser = replay.parser(__doc__)
    parser.add_argument("--groups", nargs="+", choices=("A", "C"), required=True)
    parser.add_argument("--cases", nargs="+", choices=tuple(ORIGINAL), required=True)
    parser.add_argument("--engines", nargs="+", choices=paired.ENGINES, default=["chromium"])
    parser.add_argument("--views", nargs="+", choices=("desktop", "touch"), default=["desktop", "touch"])
    sys.exit(run(parser.parse_args()))
