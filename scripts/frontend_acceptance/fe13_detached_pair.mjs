// The frozen preflight case expects three rejected bubbles immediately.
// W17-086 hides them while the controller cannot verify the selected thread.
import { button, check, fixture, narrow, pair } from './registry_fixture.mjs'
import { open, permit, selected } from './delivery_fixture.mjs'
import { hold } from './delivery_preflight_pair.mjs'

const changed = '会话状态已变化，请刷新后重新操作。'
const text = (id) => 'not sent W17-0' + id

// Install beneath hold() before it wraps fetch. Arm only once all three
// preflight GETs are paused. The first control belongs to hold(). Forward
// further reads to the service but withhold the responses until released.
async function gateControl(page, control) {
  await page.evaluate(
    ({ url, target, thread, epoch }) => {
      const next = window.fetch
      const gate = Promise.withResolvers()
      const state = (window.detachedRead = {
        armed: false,
        controls: 0,
        held: false,
        verified: false,
        release() {
          window.fetch = next
          gate.resolve()
        },
      })
      window.fetch = async function (input, init) {
        if (!state.armed || init?.method !== 'GET' || new URL(input, location.href).href !== url)
          return Reflect.apply(next, this, arguments)
        const index = ++state.controls
        const response = await Reflect.apply(next, this, arguments)
        if (index === 1) return response
        if (index === 2) {
          const value = await response.clone().json()
          state.verified =
            response.status === 200 &&
            response.headers.get('x-rc-stub') !== 'true' &&
            value.targetId === target &&
            value.epoch === epoch &&
            value.thread.id === thread &&
            value.thread.attached &&
            value.thread.canSend &&
            !value.thread.pendingUncertain &&
            !value.thread.activeTurnId &&
            !!value.inputVersion
          state.held = true
        }
        await gate.promise
        return response
      }
    },
    { url: selected + '/control', target: control.targetId, thread: control.thread.id, epoch: control.epoch },
  )
}

async function detached(page, _changes, activate) {
  const ctx = await open(page, activate)
  const quiet = () => ctx.writes.length === 0 && ctx.receipts.length === 0
  const failed = button(page, '发送失败')
  const row = (id) => page.locator('.message.user').filter({ hasText: text(id) })
  const retry = (id) => button(row(id), '发送失败')
  const visible = async (ids) => {
    if ((await failed.count()) !== ids.length) return false
    for (const id of ids) if ((await row(id).count()) !== 1 || !(await retry(id).isVisible())) return false
    return true
  }
  const alert = page.getByText(changed, { exact: true })
  const modal = page.getByRole('dialog', { name: '重新发送消息？', exact: true })
  // These two failures keep the input instead of adding a retry bubble.
  for (const [id, field, value, notice] of [
    [67, 'inputVersion', null, '无法核对输入版本，请刷新后再发送。'],
    [53, 'collaborationMode', 'plan', 'Plan 模式已变化，请核对后再发送。'],
  ]) {
    const { recent } = await hold(ctx, text(id), null, { field, value })
    await page.getByText(notice, { exact: true }).waitFor()
    check(
      'FE13.detached.W17-0' + id,
      (await ctx.input.inputValue()) === text(id) &&
        !(await row(id).count()) &&
        !(await failed.count()) &&
        !recent.items.length &&
        quiet(),
      '只改本次 H086 浏览器副本的 ' + field + '，原文保留在输入框，没有失败气泡、提交或回执查询',
    )
  }
  // Keep the two preceding rejected messages from the historical case.
  for (const [id, field, value] of [
    [70, 'canSend', false],
    [71, 'pendingUncertain', true],
  ]) {
    const { recent } = await hold(ctx, text(id), null, { field, value })
    await alert.waitFor()
    await retry(id).waitFor()
    check(
      'FE13.detached.W17-0' + id,
      !recent.items.length && quiet() && (await visible(id === 70 ? [70] : [70, 71])),
      '只改本次 H086 浏览器副本的 ' + field + '，状态已变化，原消息保留失败气泡，没有提交或回执查询',
    )
  }

  await gateControl(page, ctx.control)
  try {
    const arm = () =>
      page.evaluate(() => {
        window.detachedRead.armed = true
      })
    const { recent } = await hold(ctx, text(72), arm, { field: 'attached', value: false })
    await alert.waitFor()
    await page.waitForFunction(() => window.detachedRead.held)
    const verified = await page.evaluate(() => window.detachedRead.verified)
    check(
      'FE13.detached.W17-072',
      verified && (await alert.isVisible()) && !recent.items.length && quiet(),
      '仅将预检 H086 浏览器副本中的 attached 改为 false。出现状态变化提示，未发送，后续同一会话真实已接入的控制响应暂缓交付',
    )
    check(
      'FE13.detached.W17-086',
      (await failed.count()) === 0 &&
        (await modal.count()) === 0 &&
        (await ctx.send.count()) === 0 &&
        (await row(70).count()) === 0 &&
        (await row(71).count()) === 0 &&
        (await row(72).count()) === 0 &&
        quiet(),
      '新控制响应交付前，已失败两条和本次未发出的原文、三个重发入口均隐藏，未自动重发',
    )
  } finally {
    await page.evaluate(() => window.detachedRead.release())
  }
  await retry(72).waitFor()
  check(
    'FE13.detached.restored',
    (await visible([70, 71, 72])) && quiet() && (await modal.count()) === 0,
    '原样交付真实控制响应后，三条原文各恢复一条失败气泡及重发入口，无额外发送或回执查询',
  )
  const draft = 'separate unsent draft'
  await ctx.input.fill(draft)
  await ctx.send.waitFor()
  await activate(retry(72))
  await modal.waitFor()
  check(
    'FE13.detached.retry',
    (await button(modal, '重新发送').isVisible()) &&
      (await modal.getByText(/将用原消息和附件开始新一轮/).isVisible()) &&
      quiet(),
    '主动点击第三条失败标记只打开空闲重发确认，不提交',
  )
  await activate(button(modal, '取消'))
  await modal.waitFor({ state: 'detached' })
  check(
    'FE13.detached.cancel',
    (await visible([70, 71, 72])) && (await ctx.input.inputValue()) === draft && quiet(),
    '取消后保留独立草稿和三个失败入口，无消息写入、无重放或回执查询',
  )
}

await pair(() => fixture(narrow, detached, (req) => req.method() === 'PATCH' && permit(req)))
