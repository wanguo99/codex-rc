// Real plan item events, pending state and bounded text under the same
// subscription. Never create the goal shown in the read-only preview.
import { touchDrag } from '../../frontend/tests/workspace/touch.mjs'
import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, rust, exact, selectActive } from './plan_fixture.mjs'
const FIRST = '# Earlier proposal\n\nSimple phase'
const REVISED =
  '# Revised proposal\n\n' +
  Array.from({ length: 44 }, (_, i) => 'Acceptance condition ' + (i + 1)).join('\n\n')
async function run(page, writes, activate) {
  const { plan, goal, header, h088, path, requests, read, transcript } = await selectActive(page, activate)
  const details = () => requests.filter((q) => q.url() === h088 + 'plan').length
  const readonly = () => !writes.some((u) => u.startsWith(path + '/') && !u.startsWith(path + '/reading?'))
  const composer = page.locator('.composer-status')
  const shortcut = composer.locator('.view-plan')
  const prepare = button(plan, '创建目标')
  const action = button(plan, '创建或执行')
  const draft = page.getByLabel('会话消息输入', { exact: true })
  const text = 'draft stays'
  await draft.fill(text)
  await read('plan', () => activate(header))
  await exact(plan, '还没有方案').waitFor()
  const refresh = button(plan, '刷新')
  async function publish(step) {
    const marker = transcript.getByText(new RegExp('cue-' + step)).first()
    if (rust) {
      await signal(step)
      await marker.waitFor()
      return read('plan', () => activate(refresh))
    }
    const data = await read('plan', () => signal(step))
    await marker.waitFor()
    return data
  }
  if (rust) {
    for (const step of ['first', 'fragment', 'revised', 'shortened']) {
      const data = await publish(step)
      await exact(plan, '还没有方案').waitFor()
      const noCandidate =
        !data.proposal &&
        !data.adoptedProposal &&
        !data.proposalPending &&
        !data.thread.proposalRevision &&
        !data.thread.proposalPending &&
        !(await prepare.count()) &&
        (await action.isVisible()) &&
        !(await shortcut.count()) &&
        readonly()
      if (step === 'fragment') {
        check(
          'W19-107.unavailable',
          noCandidate && !!data.thread.activeTurnId,
          'Rust 接收同轮正文屏障后显式刷新，仍无整理中标记，未展示可采纳的增量',
        )
      } else {
        check(
          'W19-106.' + step + '.unavailable',
          noCandidate,
          'Rust ' + step + ' 原生计划完成及同通道正文后 H088 仍缺少候选与修订，未出现可用方案',
        )
      }
    }
    return
  }
  const drag = narrow ? await touchDrag(page) : undefined
  const earlier = exact(plan, 'Earlier proposal')
  const revised = exact(plan, 'Revised proposal')
  const latest = exact(plan, '最新方案')
  const prior = exact(plan, '上次方案')
  const current = button(composer, '查看计划')
  const initial = details()
  const first = await publish('first')
  await earlier.waitFor()
  await prepare.waitFor()
  await current.waitFor()
  check(
    'W19-106',
    details() > initial &&
      first.proposal.text === FIRST &&
      first.proposal.itemId === 'candidate-first' &&
      first.proposal.revision &&
      first.proposal.revision === first.thread.proposalRevision &&
      !first.proposalPending &&
      (await latest.isVisible()) &&
      (await exact(plan, 'Simple phase').isVisible()),
    '保持浮窗，原生完整计划到达后自动重读 plan，最新方案版本与会话修订一致，渲染标题和正文',
  )
  check(
    'W19-137.emptySteps',
    !first.plan &&
      !first.lastPlan &&
      (await earlier.isVisible()) &&
      (await latest.evaluate((el) => el.parentElement.open)),
    '没有阶段组时，最新完整方案默认展开',
  )
  await activate(button(plan, '关闭工作计划'))
  const reopened = await read('plan', () => activate(current))
  await earlier.waitFor()
  const opened = await plan.elementHandle()
  const count = details()
  if (narrow) {
    await activate(button(plan, '缩小工作计划'))
    await plan.focus()
    for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowUp')
  }
  await activate(current)
  check(
    'W19-009',
    details() === count &&
      (await opened.evaluate((el) => el.isConnected)) &&
      (await earlier.isVisible()) &&
      (await draft.inputValue()) === text,
    '计划浮窗打开时再次触发输入区查看计划，保留原窗口及草稿，没有第二次读取',
  )
  await opened.dispose()
  if (narrow) {
    await earlier.scrollIntoViewIfNeeded()
    await drag(earlier, 70, 180)
    await plan.waitFor({ state: 'detached' })
  }
  check(
    'W19-007',
    reopened.thread.attached &&
      !reopened.thread.activeTurnId &&
      reopened.thread.status === 'idle' &&
      reopened.proposal.revision === first.proposal.revision &&
      details() === count &&
      (await current.isVisible()) &&
      !(await page.getByRole('dialog', { name: '会话管理' }).count()) &&
      readonly(),
    (narrow ? '轻点输入区查看计划后右扫直接退回聊天' : '点击输入区查看计划') +
      '，同一空闲会话及最新修订，不恢复或启动任务',
  )
  if (narrow) {
    await read('plan', () => activate(current))
    await earlier.waitFor()
  }
  async function disclosure(summary, checks) {
    const n = details()
    for (const [id, on, key] of checks) {
      if (key) {
        await summary.focus()
        await page.keyboard.press(key)
      } else await activate(summary)
      await earlier.waitFor({ state: on ? 'visible' : 'hidden' })
      const pending = summary === prior
      check(
        id,
        details() === n &&
          (await summary.isVisible()) &&
          (await summary.evaluate((el) => el.parentElement.open)) === on &&
          (await exact(plan, 'Simple phase').isVisible()) === on &&
          (await prepare.isVisible()) !== pending &&
          readonly(),
        (key || (narrow ? '轻点' : '点击')) +
          (on ? '展开' : '收起') +
          (pending ? '整理中保留的旧方案' : '最新方案') +
          '，按原文显示或隐藏，保留标题，预览可用性不变且不重读',
      )
    }
  }
  await disclosure(latest, [
    [narrow ? 'W19-145' : 'W19-143', false],
    [narrow ? 'W19-144' : 'W19-142', true],
    ...(narrow
      ? []
      : [
          ['W19-147', false, 'Enter'],
          ['W19-146', true, 'Enter'],
          ['W19-149', false, 'Space'],
          ['W19-148', true, 'Space'],
        ]),
  ])
  const before = details()
  const pending = await publish('fragment')
  const pendingNote = exact(plan, 'Codex 正在整理新方案…')
  await pendingNote.waitFor()
  await prior.waitFor()
  check(
    'W19-107',
    details() > before &&
      pending.proposalPending &&
      pending.thread.proposalPending &&
      !pending.thread.proposalRevision &&
      pending.thread.activeTurnId &&
      (await pendingNote.isVisible()) &&
      !(await shortcut.count()),
    '新轮次方案增量引发自动读取，显示整理中，运行中保留工作状态，不把半成品作为可采纳版本',
  )
  check(
    'W19-135',
    pending.proposal.revision === first.proposal.revision &&
      pending.proposal.text === FIRST &&
      (await earlier.isVisible()) &&
      (await action.isVisible()) &&
      !(await prepare.count()) &&
      !(await plan.getByText('pending only').count()),
    '整理期间保留上次完整方案及原修订，不允许用新片段预览目标',
  )
  await disclosure(prior, [
    [narrow ? 'W19-153' : 'W19-151', false],
    [narrow ? 'W19-152' : 'W19-150', true],
    ...(narrow
      ? []
      : [
          ['W19-155', false, 'Enter'],
          ['W19-154', true, 'Enter'],
          ['W19-157', false, 'Space'],
          ['W19-156', true, 'Space'],
        ]),
  ])
  const next = await publish('revised')
  await revised.waitFor()
  await prepare.waitFor()
  await current.waitFor()
  check(
    'W19-134',
    !next.proposalPending &&
      next.proposal.revision === next.thread.proposalRevision &&
      next.proposal.revision !== first.proposal.revision &&
      next.proposal.text === REVISED &&
      next.proposal.itemId === 'candidate-revised' &&
      !next.proposal.truncated &&
      !(await prior.count()) &&
      !(await earlier.count()) &&
      (await exact(plan, 'Acceptance condition 44').isVisible()) &&
      (await prepare.isEnabled()),
    '只在完整新版本匹配会话后恢复创建目标入口，旧候选消失，末行可见',
  )
  const body = plan.locator('.progress-body')
  const top = await body.evaluate((el) => {
    el.scrollTop = 6
    return el.scrollTop
  })
  await prepare.evaluate((el) =>
    el.addEventListener(
      'click',
      () => {
        window.leavePlanAt = el.closest('.progress-body').scrollTop
      },
      { once: true, capture: true },
    ),
  )
  const preview = await read('goal', () => activate(prepare))
  const objective = goal.getByLabel('目标内容', { exact: true })
  await objective.waitFor()
  const original = exact(goal, '查看方案原文')
  const focused = await goal.locator('.task-title h2').evaluate((el) => document.activeElement === el)
  const firstTop = await goal.locator('.progress-body').evaluate((el) => el.scrollTop)
  check(
    'W19-172',
    !preview.goal.goal &&
      preview.goal.creationModes &&
      (await original.isVisible()) &&
      (await objective.inputValue()) === REVISED &&
      (await objective.isEditable()) &&
      (await original.evaluate((el) => el.nextElementSibling.textContent)) === REVISED &&
      readonly(),
    '创建目标按钮只重读同会话目标，编辑框与原文逐字等于新方案，没有写入或开工',
  )
  const back = await read('plan', async () => {
    if (narrow) {
      const title = exact(goal, '根据工作计划创建目标')
      await title.scrollIntoViewIfNeeded()
      await drag(title, 70, 175)
    } else await activate(button(goal, '返回工作计划'))
  })
  await revised.waitFor()
  await page.waitForFunction(() => document.querySelector('.plan-window .progress-body')?.scrollTop > 0)
  const restored =
    top > 0 &&
    (await page.evaluate(() => window.leavePlanAt)) === top &&
    (await body.evaluate((el) => el.scrollTop)) === top &&
    back.proposal.revision === next.proposal.revision &&
    (await plan.locator('.task-title h2').evaluate((el) => document.activeElement === el))
  check(
    'W19-055',
    restored && focused && firstTop === 0,
    '从计划切换目标并再次读取计划，各次标题获焦，目标首次顶部，计划恢复之前纵向位置',
  )
  if (narrow) {
    check(
      'W19-625',
      restored && readonly(),
      '未改写预览时右扫回工作计划，重读同一版本并恢复阅读位置，未提交目标',
    )
  }
  const last = await publish('shortened')
  await exact(plan, '方案内容已截断，无法据此创建目标。').waitFor()
  check(
    'W19-138',
    last.proposal.truncated &&
      !last.proposal.revision &&
      !last.thread.proposalRevision &&
      (await exact(plan, 'shortened preview').isVisible()) &&
      !(await prepare.count()) &&
      (await action.isVisible()) &&
      readonly(),
    '截断方案显示可读片段和截断标识，只能查看已有目标，不提供方案预览',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
