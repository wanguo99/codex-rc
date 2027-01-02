"""Check the revised H091 decision on the frozen 019 A/B pages, independent of the old 503 verdict."""

import argparse
import json
from pathlib import Path
import re
import sys

from batch import require
from candidate_controls import bound
from goal_flows import replace_once
from scripts.build.common import digest
import supplement_019_pending as old
import supplement_019_pending_results as archive

web = old.web
SUITES = {k: old.SUITES[k] for k in ("503", "404")}
BASE = "186c8d248a8fbbe63942bf57408f80800642bab5905aac9862db2b9f1858d389"

EXPOSE = """
        const summary = card.locator('details > summary')
        const command = card.getByText('echo fixture', {exact:true})
        const reason = card.getByText('模拟交互', {exact:true})
        const buttons = card.locator('button.option')
        const activate = el => mobile ? el.tap() : el.click()
        const view = el => el.isVisible()
        if (!(await card.locator('details[open]').count())) await activate(summary)
        await command.waitFor()
        await reason.waitFor()
        assert.equal(await buttons.count(),2)
        assert.equal(await card.locator('button.option:enabled').count(),2)
        observed.expanded = true
"""

INSPECT = """
        const alert = panel.getByRole('alert')
        const blockedNotice = panel.getByText('存在待核对操作，请先核对原操作结果。',{exact:true})
        const explicit = panel.getByText(/(?:暂(?:时)?(?:不可|不能|无法)|尚不能)(?:提交|作答|答复|回答|答|审批|处理)/)
        Object.assign(observed, {
          oldTitle:await view(card.getByText('合成审批',{exact:true})),
          command:await view(command),reason:await view(reason),
          choices:await buttons.count(),visibleChoices:await card.locator('button.option:visible').count(),
          disabled:await card.locator('button.option:disabled').count(),
          retry:await panel.getByRole('button',{name:/重读|重新核验|重试|刷新/}).count(),
          genericReadError:await view(alert.filter({hasText:'暂时无法读取此连接的 Codex 数据。'})),
          blockedNotice:await view(blockedNotice),explicit:await view(explicit.first()),
          editable:await input.count() === 1 && await input.isEditable(),
        })
        if (status === 503 && await view(reject) && await reject.isDisabled()) {
          await reject.scrollIntoViewIfNeeded()
          const point = await reject.evaluate(el => {
            const rect = el.getBoundingClientRect()
            const x = rect.x + rect.width/2, y = rect.y + rect.height/2
            return el.contains(document.elementFromPoint(x,y)) ? {x,y} : null
          })
          observed.pointer = !!point
          if (point) {
            if (mobile) await page.touchscreen.tap(point.x,point.y)
            else await page.mouse.click(point.x,point.y)
            await tick(page)
          }
        }
        quiet()
        info.step='restore'
        if (status === 503) {
          const close = panel.getByRole('button',{name:'关闭待处理交互',exact:true})
          if (await view(close)) await activate(close)
          await card.waitFor({state:'detached'})
          await ctx.showSessionList()
        }
        if (status === 404) await page.unroute(detail)
"""

MANUAL = """
        if (status === 503) {
          const quick = west.getByRole('button',{name:'快捷处理 项目 B',exact:true})
          await quick.waitFor()
          await quick.evaluate(el => el.addEventListener('click',event => {
            window.__h091Click = event.isTrusted
          },{capture:true,once:true}))
          const waiting = page.waitForResponse(r => r.request() === manual)
          waiting.catch(() => undefined)
          await activate(quick)
          const applied = await waiting
          observed.manual = ids.get(applied.request())
          assert.equal(applied.request().headers()['x-rc-device'],'fixture-device')
          assert.equal(observed.manual,after+1)
          await page.unroute(detail)
        }
"""


def scripts():
    require(digest(Path(old.__file__)) == BASE, "Review changed denial harness")
    body = old.scripts()["control"].decode()
    body = replace_once(
        body, "      const ids =", "      let manual\n      const observed = {}\n      const ids ="
    )
    body = replace_once(
        body, "        await input.fill(western)", EXPOSE + "        await input.fill(western)"
    )
    body = replace_once(body, "await page.route(detail, route =>", "await page.route(detail, async route =>")
    body = replace_once(
        body,
        "          denied = true",
        """
          if (status === 503 && await page.evaluate(() => window.__h091Click === true)) {
            if (!manual) manual = q
            return route.fallback()
          }
          denied = true""",
    )
    start = body.index("        // Keep all denial requirements")
    end = body.index("        const after = serial", start)
    body = body[:start] + INSPECT + body[end:]
    body = replace_once(
        body, "        const renewed = await recovered", MANUAL + "        const renewed = await recovered"
    )
    body = replace_once(
        body,
        "        info.draftRestored =",
        """
        observed.reenabled = await card.locator('button.option:enabled').count()
        observed.restored = await text.isVisible() && await input.isVisible() && await ready.isVisible()
        if (status === 503) assert.equal(info.recovered,observed.manual)
        info.draftRestored =""",
    )
    body = replace_once(
        body,
        "        console.log('H091 '",
        "        console.log('DETAIL ' + JSON.stringify(observed))\n        console.log('H091 '",
    )
    return {"control": body.encode()}


def verdict(row, detail):
    if row["step"] != "complete" or not detail.get("expanded") or not detail.get("restored"):
        return False
    if detail.get("reenabled") != 2 or any(detail[k] for k in ("oldTitle", "command", "reason", "choices")):
        return False
    if row["status"] == 404:
        return old.matches(row)
    # The approved 503 rule removes old content and controls, including disabled controls.
    snap = row["snapshot"]
    return bool(
        detail["explicit"]
        and detail["editable"]
        and detail["manual"] == row["recovered"]
        and not any(snap[k] for k in ("cards", "ready", "choices", "warning"))
        and all(snap[k] for k in ("historyVisible", "inputVisible", "draft", "row", "selected"))
        and row["draftRestored"]
        and row["westDraft"]
        and not row["actions"]
        and not row["errors"]
        and set(row["pending"]) == {200}
        and row["failed"] < row["recovered"]
        and [row["failed"], 503] in row["reads"]
        and [row["recovered"], 200] in row["reads"]
    )


def parse(name, text, code):
    # Reuse the typed TAP and HTTP validators. The legacy 503 predicate required a retained card.
    parsed = bound(old.parse, matches=lambda row: row["step"] == "complete")(name, text, code)
    extra = [json.loads(x) for x in re.findall(r"^# DETAIL (.+)$", text, re.M)]
    flags = set(
        "expanded oldTitle command reason genericReadError blockedNotice explicit editable pointer restored".split()
    )
    numbers = {"choices", "visibleChoices", "disabled", "manual", "reenabled", "retry"}
    for row, detail in zip(parsed["observations"], extra, strict=True):
        require(
            set(detail) <= flags | numbers
            and all(type(v) is bool if k in flags else type(v) is int and v >= 0 for k, v in detail.items()),
            "Unreviewed detail",
        )
        row.update(detail=detail, conforms=verdict(row, detail))
    if any(not r["conforms"] for r in parsed["observations"]) and not code:
        parsed["state"] = "difference"
    return parsed


inputs = bound(old.inputs, SUITES=SUITES)
execute = bound(old.execute, __file__=__file__, SUITES=SUITES, scripts=scripts, parse=parse)
run = bound(web.run, inputs=inputs, execute=execute)
collect = bound(archive.collect, probe=sys.modules[__name__])
export = bound(archive.export, collect=collect)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    status = run(
        args.matrix.resolve(strict=True),
        args.output.absolute(),
        (Path.home() / ".cache/ms-playwright").resolve(strict=True),
        ["chromium"],
    )
    report = export([args.output.absolute()])
    with (args.output / "decision.json").open("x") as out:
        print(json.dumps(report, sort_keys=True, indent=2), file=out)
    raise SystemExit(status)
