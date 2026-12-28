import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const confirm = (p) => button(p, '确认应用')
const notice = (p) => p.getByText(/会话或设置已变化，本次未提交。请重新核对/)
const account = (p) => p.locator('button').filter({ hasText: /关闭计划工具/ })
const endpoint = '/api/v2/targets/east/threads/shared/plan-release'
export async function blocked(p, fixture, apply, reason) {
  const id = { 无法核对会话: 'W19-432', 待交互请求: 'W19-433', 当前轮结束: 'W19-434' }[reason]
  check(
    id,
    [
      await apply.isDisabled(),
      await p.getByText(new RegExp(reason)).isVisible(),
      await confirm(p).count(),
      fixture.reads,
      fixture.writes,
    ],
    [true, true, 0, ['tool'], []],
  )
}
export async function invalidate(p, fixture, invalid, apply) {
  const id = invalid.disabled ? 'W19-448' : invalid.thread.goalRevision === 2 ? 'W19-446' : 'W19-447'
  const message = invalid.thread?.needsAttention ? p.getByText(/待交互请求/) : notice(p)
  check(
    id,
    [
      await message.isVisible(),
      await apply.isDisabled(),
      await confirm(p).count(),
      fixture.reads.at(-1),
      fixture.writes,
    ],
    [true, !!invalid.disabled || !!invalid.thread?.needsAttention, 0, 'release', []],
  )
}
export async function lock(p, panel, mode, locked) {
  const id = 'W19-445'
  check(
    id,
    [
      await mode(panel).isDisabled(),
      await account(panel).isDisabled(),
      await confirm(p).count(),
      await p.locator('[data-swipe=task]').count(),
    ],
    [locked, locked, Number(locked), 0],
  )
}
export async function verify(p, fixture, patch, ready, target, apply, summary) {
  const busy = 'W19-436',
    pending = 'W19-437',
    goal = 'W19-438',
    waiting = 'W19-439',
    unsaved = 'W19-440',
    stale = 'W19-442',
    scope = 'W19-443',
    bad = 'W19-444',
    inspect = 'W19-435',
    late = 'W19-794',
    revision = 'W19-446',
    todo = 'W19-447',
    fold = 'W19-448',
    locked = 'W19-445'
  const invalid = /无法核对会话/
  await patch(p, { scope: target, thread: ready, disabled: false })
  check(todo, [await notice(p).isVisible(), await apply.isEnabled(), fixture.writes], [true, true, []])
  const original = fixture.release
  for (const [id, changes, reason] of [
    [busy, { state: 'busy' }, /请等当前轮结束后再应用/],
    [pending, { state: 'pending' }, /处理待交互请求.*等待排队消息/],
    [goal, { state: 'goal' }, /有活动目标.*完成或暂停.*原目标会保留/],
    [waiting, { state: 'waiting' }, /等待会话卸载.*手动恢复/],
    [unsaved, { state: 'unsaved' }, /尚无可恢复的历史记录/],
    [stale, { enabled: false }, /设置已变化，请收起后重新展开/],
    [scope, { epoch: 'old' }, invalid],
    [scope, { targetId: 'west' }, invalid],
    [scope, { threadId: 'other' }, invalid],
    [bad, { revision: null }, invalid],
    [bad, { revision: 'z'.repeat(64) }, invalid],
    [bad, { revision: 'a'.repeat(63) }, invalid],
  ]) {
    fixture.release = { ...original, ...changes }
    const reply = p.waitForResponse('**/plan-release?*')
    await apply.click()
    const response = await reply
    await p.getByText(reason).waitFor()
    await apply.and(p.locator('button:enabled')).waitFor()
    check(
      id,
      [
        await p.getByText(reason).isVisible(),
        await confirm(p).count(),
        fixture.writes,
        await response.json().then((j) => Object.keys(changes).map((key) => j[key])),
      ],
      [true, 0, [], Object.values(changes)],
    )
  }
  fixture.release = original
  const release = '**/targets/east/threads/shared/plan-release?*'
  for (const [id, change] of [
    [revision, { thread: { ...ready, goalRevision: 2 } }],
    [todo, { thread: { ...ready, pendingCount: 1 } }],
    [fold, { disabled: true }],
  ]) {
    const hold = Promise.withResolvers()
    const sent = p.waitForRequest(release)
    const handler = async (route) => {
      await hold.promise
      await route.fallback()
    }
    await p.route(release, handler)
    try {
      await apply.tap()
      const req = await sent
      await p.getByText('正在核对会话…', { exact: true }).waitFor()
      const url = new URL(req.url())
      check(
        inspect,
        [req.method(), url.pathname, url.searchParams.get('epoch'), fixture.writes],
        ['GET', endpoint, 'once', []],
      )
      check(
        locked,
        [await account(p).isDisabled(), await apply.isDisabled(), await confirm(p).count()],
        [true, true, 0],
      )
      await patch(p, change)
      await p.getByText(/正在核对会话/).waitFor({ state: 'hidden' })
      await patch(p, { scope: target, thread: ready, disabled: false })
      await notice(p).waitFor()
    } finally {
      hold.resolve()
      await p.unroute(release, handler)
    }
    await p.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
    )
    check(
      id,
      [await notice(p).isVisible(), await apply.isEnabled(), await confirm(p).count(), fixture.writes],
      [true, true, 0, []],
    )
    await apply.tap()
    await confirm(p).waitFor()
    check(late, [await notice(p).count(), await confirm(p).isEnabled(), fixture.writes], [0, true, []])
    await button(p, '取消').tap()
  }
  await apply.tap()
  await confirm(p).waitFor()
  await summary.evaluate((e) => e.click())
  await confirm(p).waitFor({ state: 'hidden' })
  check(
    fold,
    [await p.locator('.plan-tool').evaluate((e) => e.open), await notice(p).count(), fixture.writes],
    [false, 1, []],
  )
  fixture.release = { ...original, revision: null, state: 'waiting', pendingOperationId: 'a'.repeat(32) }
  await summary.tap()
  await apply.tap()
  await p.getByText(/应用结果待核对/).waitFor()
  check(
    locked,
    [
      await account(p).isDisabled(),
      await apply.count(),
      await button(p, '核对结果').isEnabled(),
      await p.getByText('a'.repeat(32), { exact: true }).isVisible(),
      fixture.writes,
    ],
    [true, 0, true, true, []],
  )
}
