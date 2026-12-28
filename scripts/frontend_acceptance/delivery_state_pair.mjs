import assert from 'node:assert/strict'
import { button, mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { open, firstText, turn, selected, permit, message, matches } from './delivery_fixture.mjs'
import { stage, until } from './interaction_pair.mjs'
import { hold } from './delivery_preflight_pair.mjs'
const swap = process.env.RC_TASK_SCENARIO === 'swap'
let armed = false
function protect(req) {
  if (!permit(req)) return false
  if (req.method() === 'PATCH') return true
  if (
    !armed ||
    swap ||
    mode !== 'python' ||
    req.url() !== selected + '/messages' ||
    !message(req.postDataJSON(), firstText, null)
  )
    return false
  armed = false
  return true
}
async function run(page, _writes, activate) {
  let versions
  page.on('websocket', (ws) =>
    ws.on('framereceived', ({ payload }) => {
      const msg = JSON.parse(payload)
      if (msg.type === 'targets.changed') versions = msg.targets
    }),
  )
  const ctx = await open(page, activate)
  const { control, writes, input, stop } = ctx
  assert.ok(control.thread.attached && !writes.length)
  if (swap) {
    assert.equal(control.thread.activeTurnId, turn)
    const prompt = page.getByRole('dialog', { name: '停止当前任务？' })
    const draft = 'Leave this draft in place'
    const { fresh } = await hold(
      {
        ...ctx,
        input: {
          fill: async (value) => {
            await input.fill(value)
            await activate(stop)
            await prompt.waitFor()
          },
        },
        send: button(prompt, '确认停止'),
      },
      draft,
      async () => {
        const prev = versions[control.targetId].revision
        assert.ok(!(await prompt.count()))
        await stage('swap')
        await until(() => versions[control.targetId].revision > prev)
      },
    )
    await stop.waitFor()
    await page.getByText('会话状态已变化，请刷新后重新操作。', { exact: true }).waitFor()
    check(
      'W17-209',
      !writes.length &&
        fresh.thread.activeTurnId === 'replaced' &&
        fresh.thread.status === 'active' &&
        (await input.inputValue()) === draft,
      '确认中断后暂缓三项预检，合成源自然结束原轮并启动另一轮，实读控制提示状态已变。零中断请求且原稿保留，未触发 H093',
    )
    return
  }
  assert.equal(control.thread.status, 'systemError')
  assert.ok(!control.thread.activeTurnId)
  const old = page.locator('.message.user').filter({ hasText: 'Do not repeat this old input' })
  await old.waitFor()
  assert.ok(!writes.length)
  if (mode === 'rust') {
    if (await input.isEnabled()) await input.fill(firstText)
    check(
      'FE6.systemError.blocked',
      !control.thread.canSend && (await page.locator('button.send').isDisabled()) && !writes.length,
      'Rust 返回 systemError 但未授予 canSend，入口不可发送，未探测 H096',
    )
    return
  }
  await page.locator('.turn-failure').filter({ hasText: 'Synthetic failed turn' }).waitFor()
  const accepted = page.waitForResponse(selected + '/messages')
  const { fresh } = await hold(ctx, firstText, () => {
    armed = true
  })
  const acknowledged = await accepted
  await ctx.sent(1).waitFor()
  check(
    'W17-040',
    fresh.thread.status === 'systemError' &&
      fresh.thread.canSend &&
      !fresh.thread.activeTurnId &&
      writes.length === 1 &&
      !armed &&
      matches(await acknowledged.json(), writes[0].operationId) &&
      (await old.count()) === 1,
    'Python 从带真实失败正文的 systemError 轮次手动发送新内容，重新核对无活动轮，仅启动一次新轮且未重播旧输入。未测额度恢复变体',
  )
}
await pair(() => fixture(narrow, run, protect))
