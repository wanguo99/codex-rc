import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { commonSessionActions, openSessionMenu } from '../session-inspection.mjs'
import { fixtureDeployment } from '../fixture-deployment.mjs'

const chunk = '**/assets/SshTerminal-*.js'
const channel = '**/api/v2/terminal'
const entry = (page) => page.getByRole('button', { name: 'SSH 终端', exact: true })

for (const explicit of [true, false]) {
  test(
    'W23-001–002: ' +
      (explicit ? 'Rust disabled flag' : 'absent capability') +
      ' ignores stale inventory and never starts terminal transport',
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page } = ctx
          ctx.a.terminalSlots = [{ slot: 1, instance: 'a'.repeat(32), state: 'active', confirmedAt: 17 }]
          ctx.updateAttention(false, undefined, false)
          let chunks = 0,
            sockets = 0
          await page.route(chunk, (route) => {
            chunks++
            return route.abort()
          })
          await page.routeWebSocket(channel, () => {
            sockets++
          })
          await loginWorkspace(ctx)
          await ctx.sessionRow('项目 A').locator('.thread-row').click()
          await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
          assert.equal(await entry(page).count(), 0)
          const group = commonSessionActions(await openSessionMenu(page))
          await group.waitFor()
          assert.equal(await group.locator('.terminal-summary').count(), 0)
          assert.equal(await entry(page).count(), 0)
          assert.deepEqual([chunks, sockets], [0, 0])
        },
        {
          deployment: () => {
            const marker = fixtureDeployment({ sshTerminal: false })
            if (explicit) return { ...marker, coreSessionsOnly: true }
            delete marker.sshTerminal
            return marker
          },
          ...(!explicit && { viewport: { width: 390, height: 820 }, hasTouch: true }),
        },
      ),
  )
}

test('W23-003,006–007,009–010: replacing the selection releases a cold handshake before the first open', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      ctx.updateAttention(false, undefined, false)
      const gate = Promise.withResolvers()
      let chunks = 0,
        sockets = 0,
        closed = 0,
        control = 0,
        bytes = 0
      await page.route(chunk, async (route) => {
        chunks++
        await gate.promise
        await route.continue()
      })
      await page.routeWebSocket(channel, (ws) => {
        sockets++
        ws.onClose(() => closed++)
        ws.onMessage((data) => {
          if (typeof data === 'string') control++
          else bytes += data.length
        })
      })
      try {
        await loginWorkspace(ctx)
        await ctx.sessionRow('项目 A').locator('.thread-row').click()
        const request = page.waitForRequest(chunk)
        await entry(page).click()
        await request
        await page.getByText('正在打开 SSH 终端…', { exact: true }).waitFor()
        await entry(page).click()
        for (let i = 0; i < 100 && !sockets; i++) await page.waitForTimeout(20)
        assert.deepEqual([chunks, sockets, closed, control, bytes], [1, 1, 0, 0, 0])
        await ctx.sessionRow('项目 B').locator('.thread-row').click()
        await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
        for (let i = 0; i < 100 && !closed; i++) await page.waitForTimeout(20)
        assert.deepEqual([sockets, closed, control, bytes], [1, 1, 0, 0])
        const response = page.waitForResponse(chunk)
        gate.resolve()
        await (await response).finished()
        await page.evaluate(() => new Promise(requestAnimationFrame))
        assert.equal(await page.getByRole('region', { name: 'SSH 终端' }).count(), 0)
        assert.deepEqual([sockets, closed, control, bytes], [1, 1, 0, 0])
        assert.deepEqual(ctx.commandWrites, [])
      } finally {
        gate.resolve()
      }
    },
    { terminal: true },
  ))
