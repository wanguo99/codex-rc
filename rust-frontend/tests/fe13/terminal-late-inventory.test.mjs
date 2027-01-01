import assert from 'node:assert/strict'
import { EventEmitter, once } from 'node:events'
import test from 'node:test'
import { commonSessionActions, openSessionMenu } from '../session-inspection.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

for (const touch of [false, true]) {
  const activate = (el) => (touch ? el.tap() : el.click())
  test(
    'F20-025 a late inspection keeps the replacement summary and open instance · ' +
      (touch ? 'touch' : 'desktop'),
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, a, sessionRow, versions, publish } = ctx
          page.setDefaultTimeout(8000)
          const old = { slot: 2, instance: 'c'.repeat(32), state: 'active', confirmedAt: 1720000000000 }
          const replacement = {
            ...old,
            instance: 'd'.repeat(32),
            state: 'idle',
            confirmedAt: old.confirmedAt + 60000,
          }
          a.terminalSlots = [old]
          const events = new EventEmitter()
          const next = (name) => once(events, name, { signal: AbortSignal.timeout(8000) })
          const requests = []
          await page.routeWebSocket('**/api/v2/terminal', (ws) => {
            ws.onMessage((raw) => {
              assert.equal(typeof raw, 'string')
              const frame = JSON.parse(raw)
              if (frame.type === 'resize' || frame.type === 'close') return
              requests.push([
                frame.type,
                frame.targetId,
                frame.threadId,
                frame.epoch,
                frame.slot,
                frame.instance,
              ])
              if (frame.type === 'inspect') events.emit('inspect', ws)
              else {
                assert.equal(frame.type, 'open')
                ws.send(
                  JSON.stringify({
                    type: 'ready',
                    slot: frame.slot,
                    persistent: true,
                    resumed: true,
                    inspect: true,
                    user: 'fixture',
                    host: 'host.invalid',
                    port: 22,
                    instances: { [frame.slot]: frame.instance },
                  }),
                )
              }
            })
            ws.onClose(() => events.emit('closed'))
          })
          ctx.updateAttention(false, undefined, false)
          await loginWorkspace(ctx)
          await activate(sessionRow('项目 A'))
          const menu = await openSessionMenu(page)
          const summary = commonSessionActions(menu).locator('.terminal-summary')
          assert.match(await summary.getAttribute('aria-label'), /运行中/)
          const pending = next('inspect')
          await activate(summary)
          const [ws] = await pending
          await summary.filter({ hasText: '正在核对终端' }).waitFor()
          a.terminalSlots = [replacement]
          versions.east.revision++
          publish()
          await menu.getByRole('button', { name: /刷新终端状态.*前台空闲/ }).waitFor()
          const closed = next('closed')
          ws.send(
            JSON.stringify({ type: 'inventory', slots: [{ ...old, confirmedAt: old.confirmedAt + 1000 }] }),
          )
          await closed
          await summary.filter({ hasText: '前台空闲' }).waitFor()
          assert.match(await summary.getAttribute('aria-label'), /前台空闲/)
          assert.equal(await page.getByText('终端状态未知，已保留上次记录。').count(), 0)
          await activate(menu.getByRole('button', { name: '关闭会话管理' }))
          await activate(page.getByRole('button', { name: 'SSH 终端', exact: true }))
          if (touch) {
            const menuButton = page.getByRole('button', { name: '终端 2 管理', exact: true })
            if ((await menuButton.getAttribute('aria-expanded')) !== 'true') await menuButton.tap()
          }
          await page.getByText('已接回持久终端', { exact: true }).waitFor()
          assert.deepEqual(requests, [
            ['inspect', 'east', a.id, 'east-epoch', undefined, undefined],
            ['open', 'east', a.id, 'east-epoch', replacement.slot, replacement.instance],
          ])
        },
        {
          terminal: true,
          hasTouch: touch,
          viewport: touch ? { width: 390, height: 844 } : { width: 1360, height: 840 },
        },
      ),
  )
}
