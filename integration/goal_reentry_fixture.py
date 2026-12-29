"""Read-only editor re-entry in a disposable copy of the fixed FE8 permission fixture."""

from hashlib import sha256

from current_goals import select_goals

OPENED = "FE8.H088.plan", "FE8.H088.goal"
TAIL = "FE8.intents", "FE3.account.scope"
SCENARIO = "goal-reentry"
DETAIL = "goal-reentry-detail"
DRAFT = {"edit", "proposal", "empty", "other"}
WRITES = ("thread/goal/set", "thread/goal/clear", "thread/settings/update", "turn/start", "turn/steer")

# The prefix selects the signed-in synthetic target, checks the initial plan and goal scope, and
# enters an edit distinct from the proposal. Leave the browser-only H045 route and task permit intact.
START = "    const control = goalReads()\n    await page.route(api + 'targets', deny)"
END = "    return restore('default', 'permission')"
PROBE = """    const restoredView = process.env.RC_REENTRY_WEB === 'original'
    const active = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
    const header = button(page.locator('.chat-header'), '工作计划')
    const permission = '暂时无法开始，请核对会话状态和操作权限。'
    const goalCount = () => reads.filter(r => r.url() === path + '/details?section=goal').length
    const observe = async (phase) => {
      const alerts = '[role=alert]:visible,.error:visible'
      const state = [
        Number(await active.isVisible()),
        Number(await view.isVisible()),
        Number(await input.isVisible()),
        await exact(view, permission).count(),
        await view.locator(alerts).count(),
        await page.locator(alerts).count(),
        Number(await page.evaluate(value =>
          document.body.textContent.includes(value) ||
          [...document.querySelectorAll('textarea,input')].some(el => el.value === value), draft)),
      ]
      check('INT.reentry.' + phase + '.' + state.join('.'), !ids.length,
        '仅记录会话行、预览、编辑框、预览内权限提示、预览内与全页错误数及编辑值是否仍在页面')
    }
    const directory = async (act, expected) => {
      const [r] = await Promise.all([
        page.waitForResponse(r => r.url() === api + 'targets' && r.request().method() === 'GET'),
        act(),
      ])
      const env = (await r.json()).items.find(item => item.id === scope.target)
      check('INT.reentry.' + (expected ? 'restored' : 'denied'),
        r.ok() && r.headers()['x-rc-stub'] !== 'true' && denied > 0 &&
        env?.manageable === expected && env.connectionState === 'online' &&
        goalCount() === 1 && !ids.length,
        '同一在线目标的管理标记，目标读取仍为首次，未提交')
    }
    check('INT.reentry.distinct', draft !== plan.proposal.text && goalCount() === 1,
      '原方案和未提交编辑彼此不同')
    const control = goalReads()
    await page.route(api + 'targets', deny)
    try {
      await directory(() => signal('default'), false)
      if (restoredView) {
        await exact(view, permission).waitFor()
        check('INT.reentry.retained',
          (await control.observed((thread, ops, env) =>
            env.manageable === false && !ops.length && thread.proposalRevision === original &&
            thread.status === 'idle' && !thread.pendingCount && !thread.activeTurnId &&
            thread.modeRevision && thread.modeRevision !== initial.modeRevision &&
            thread.collaborationMode === 'default')) &&
          await input.isEditable() && (await input.inputValue()) === draft &&
          await start.isDisabled() && await pause.isDisabled(),
          '原版保留未提交编辑，两种创建按钮禁用')
      } else {
        await view.waitFor({ state: 'hidden' })
        check('INT.reentry.dismissed', !(await input.isVisible()) && !ids.length,
          '新版目标预览已撤下，记录输入可见性')
      }
      await observe('during')
    } finally {
      await page.unroute(api + 'targets', deny)
    }
    if (restoredView) {
      await restore('default', 'permission')
      await observe('live')
      // Closing is an explicit extra control, after confirming the retained draft.
      await activate(button(view, '关闭任务目标'))
      await view.waitFor({ state: 'hidden' })
    } else {
      await signal('default')
    }
    // An ordinary read-only visit to the connection manager forces a fresh real H045.
    const manager = dialog(page, '连接管理')
    await directory(() => activate(button(page, '连接管理')), true)
    await activate(button(manager, '关闭管理面板'))
    await manager.waitFor({ state: 'hidden' })
    await observe('after')
    check('INT.reentry.noAutomaticGoal', !(await view.isVisible()) && goalCount() === 1 && !ids.length,
      '撤掉模拟条件后目标没有自动打开或提交')
    await active.waitFor()
    check('INT.reentry.sameRow', (await active.getAttribute('data-thread-id')) === scope.id,
      '选回原会话行')
    if (!(await header.isVisible())) await activate(active)
    await exact(page.locator('.transcript'), 'alpha paired message').waitFor()
    const nextPlan = await details(page, activate, header, 'plan')
    const next = await details(page, activate, button(panel, '创建目标'), 'goal')
    await input.waitFor()
    await start.and(view.locator(':enabled')).waitFor()
    check('INT.reentry.sameProposal',
      nextPlan.proposal?.revision === original && nextPlan.proposal?.text === plan.proposal.text &&
      next.thread.attached && next.thread.proposalRevision === original &&
      next.thread.status === 'idle' && !next.thread.pendingCount && !next.thread.activeTurnId &&
      next.thread.collaborationMode === 'default' && next.thread.modeRevision &&
      next.goal?.creationModes && !next.goal.goal &&
      goalCount() === 2 && !ids.length && await pause.isEnabled(),
      '原目标、原代次、原方案、原会话，两次目标读取，未创建或恢复目标')
    const current = await input.inputValue()
    const content = current === draft ? 'edit' : current === plan.proposal.text
      ? 'proposal' : current === '' ? 'empty' : 'other'
    check('INT.reentry.value.' + content, !ids.length, '只记录内容与原编辑、原方案是否相同')
    await observe('opened')
    return"""

# Run this alternative in a new instance. Re-opening the preview first could hide an existing
# "previous draft" disclosure, which only the ordinary, non-editing details view can display.
DIRECT = (
    PROBE.split("    const nextPlan =")[0]
    + """    await activate(button(page, '当前会话更多操作'))
    const common = dialog(page, '会话管理').getByRole('region', { name: '常用操作', exact: true })
    const next = await details(page, activate, button(common, '任务目标'), 'goal')
    await button(view, '创建目标').waitFor()
    const saved = exact(view, '之前编辑的目标草稿')
    const summaries = await saved.count()
    check('INT.reentry.sameDetails',
      next.thread.attached && next.thread.proposalRevision === original &&
      next.thread.status === 'idle' && !next.thread.pendingCount && !next.thread.activeTurnId &&
      next.thread.collaborationMode === 'default' && next.thread.modeRevision &&
      next.goal?.creationModes && !next.goal.goal && summaries <= 1 &&
      !(await input.isVisible()) && goalCount() === 2 && !ids.length,
      '同一目标、代次、会话及原方案，进入不在编辑状态的任务目标详情')
    let content = 'absent'
    if (summaries) {
      await activate(saved)
      const previous = view.locator('details').filter({ has: saved }).locator('.task-text')
      await previous.waitFor()
      content = (await previous.textContent()) === draft ? 'edit' : 'other'
    }
    check('INT.reentry.value.' + content, !ids.length, '记录是否提供上次编辑入口及对应文字')
    await observe('opened')
    return"""
)

NATIVE = """        if self.sequence != CASES["permission"]:
            assert self.calls("thread/goal/get") == [THREAD]
            return
        assert self.calls("thread/goal/get") == [THREAD] * 2
        import json
        from pathlib import Path

        methods = (
            "thread/goal/get", "thread/resume", "thread/goal/set", "thread/goal/clear",
            "thread/settings/update", "turn/start", "turn/steer",
        )
        result = {k: len(self.calls(k)) for k in methods}
        with Path("/r/native.json").open("x") as output:
            json.dump(result, output)"""


def replace_probe(text, *, details=False):
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) >= text.index(END):
        raise ValueError("Review source of permission probe")
    return text.split(START)[0] + (DIRECT if details else PROBE) + text.split(END)[1]


def install(src, group, *, details=False):
    """Only edit the extracted temporary fixture. The original one-read assertions stay upstream."""
    select_goals(src, ["goalcheck-permission"], group)
    folder = src / "scripts/frontend_acceptance"
    script = folder / "goal_limits_pair.py"
    browser = script.with_suffix(".mjs")
    old = '        assert self.calls("thread/goal/get") == ' + (
        "[THREAD]" if group in "CD" else '([THREAD] if backend == "python" else [])'
    )
    text = script.read_text()
    if text.count(old) != 1:
        raise ValueError("Review native verification")
    replacement = replace_probe(browser.read_text(), details=details)
    script.write_text(text.replace(old, NATIVE))
    browser.write_text(replacement)
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in (script, browser)}
