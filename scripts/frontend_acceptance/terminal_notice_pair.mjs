import assert from 'node:assert/strict'
import { api, button, check } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { attach, confirmed, exact, probe, signal, until } from './terminal_probe.mjs'
async function run(ctx) {
  const { page, panel } = ctx
  const alt = page.locator('.thread-entry').filter({ has: exact(page, 'beta current') })
  await alt.waitFor({ state: 'attached' })
  assert.equal(await alt.getAttribute('data-thread-id'), ctx.thread)
  const s = await attach(ctx)
  const key = button(panel, '恢复会话')
  await key.waitFor()
  const host = await panel.locator('header strong').getAttribute('title')
  const active = await panel.elementHandle()
  for (const [name, id] of [
    ['beta', 'W23-354'],
    ['alpha', 'W23-355'],
  ]) {
    const original = name === 'alpha'
    const { target, ticket, epoch } = await signal(name)
    assert.equal(target === ctx.target, original)
    const base = api + 'targets/' + encodeURIComponent(target)
    const path = base + '/threads/' + encodeURIComponent(ctx.thread)
    if (!original) {
      const other = readerAccess()
      other.select(base, ctx.thread)
      // The page-level route is limited to the same seen/reading policies on
      // the second synthetic target. All other requests retain fixture guards.
      await page.route(base + '/**', (route) =>
        other.permit(route.request()) ? route.continue() : route.fallback(),
      )
    }
    const link = api + 'notifications/open/' + encodeURIComponent(ticket)
    const [got, selected] = await Promise.all([
      page.waitForResponse(link),
      page.waitForResponse(path + '/control'),
      page.evaluate(
        (ticket) =>
          navigator.serviceWorker.dispatchEvent(
            new MessageEvent('message', { data: { type: 'rc-open-notice', ticket } }),
          ),
        ticket,
      ),
    ])
    const record = await got.json()
    const data = await selected.json()
    await page
      .locator('.chat-header')
      .filter({ hasText: name + ' current' })
      .waitFor()
    await key.waitFor({ state: original ? 'visible' : 'detached' })
    await until(() => active.evaluate((el) => el.isConnected))
    check(
      id,
      got.ok() &&
        record.target === target &&
        record.thread === ctx.thread &&
        selected.ok() &&
        data.epoch === epoch &&
        data.thread.id === ctx.thread &&
        data.thread.attached &&
        (await panel.locator('header strong').getAttribute('title')) === host &&
        ctx.streams.length === 1 &&
        !s.closed &&
        s.sent.join() === 'open' &&
        !s.frames &&
        (await confirmed(ctx)),
      '临时设备使用受控签发的回环通知票据。Python 实际核对授权、设备和已加载会话。' +
        (original
          ? '通知回到原目标，原面板恢复会话入口重新出现'
          : '通知切到另一已授权目标的同 ID 会话，原面板保留但恢复会话入口消失') +
        '。单条原终端保持，无输入，不涉及外部推送',
    )
  }
}
await probe(run)
