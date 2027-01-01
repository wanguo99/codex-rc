// The startup catalogue read and the connection sheet share the target URL.
// Hold the independent socket bootstrap and pause after login, then count every GET across both views and each write.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const button = (scope, name) => scope.getByRole('button', { name, exact: true })
const url = '**/api/v2/targets'
const stem = url + '/east'
const binding = { address: '192.0.2.37', port: 22, linuxUser: 'fixture', hostFingerprint: 'synthetic-host' }

test('W06-044 reject a peer response, ignore operation-only updates and refresh on a verified change', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, targets } = ctx
      page.setDefaultTimeout(5000)
      ctx.updateAttention(false, undefined, false)
      await page.clock.install()
      await loginWorkspace(ctx)
      await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1000)
      const east = targets.find((t) => t.id === 'east')
      for (const target of targets) target.connectionState = 'offline'
      let lists = 0
      const writes = []
      const status = {
        targetId: 'east',
        state: 'offline',
        connectionEpoch: 'east-epoch',
        binding,
        recoveryPolicy: 'disabled',
        recoveryRevision: 7,
      }
      await page.route(url, (route) => {
        assert.equal(route.request().method(), 'GET')
        lists++
        return route.fallback()
      })
      await page.route(stem + '/reconnect', (route) => {
        assert.equal(route.request().method(), 'POST')
        writes.push(route.request().postDataJSON())
        const json = writes.length === 1 ? { ...status, targetId: 'west', state: 'online' } : status
        return route.fulfill({ json })
      })
      await page.route(stem + '/credentials', (route) =>
        route.fulfill({
          json: { active: null, candidate: null, canRememberPassword: true, savedPassword: null },
        }),
      )
      await page.route(stem + '/status', (route) => route.fulfill({ json: status }))
      await button(page, '连接管理').click()
      const panel = page.getByRole('dialog', { name: '连接管理', exact: true })
      const card = (id) => panel.locator('[data-environment-id=' + id + ']')
      const row = card('east')
      const state = (id) => card(id).locator('.device-state').getAttribute('data-state')
      const reconnect = button(row, '连接')
      await row.locator('.device-state[data-state=offline]').waitFor()
      assert.equal(lists, 1)
      await reconnect.click()
      await row.getByRole('alert').waitFor()
      await page.clock.runFor(300)
      assert.deepEqual([lists, await state('east'), await state('west')], [1, 'offline', 'offline'])
      assert.equal(writes.length, 1)
      east.connectionState = status.state = 'online'
      await Promise.all([page.waitForResponse(url), reconnect.click()])
      await row.locator('.device-state[data-state=online]').waitFor()
      await page.clock.runFor(300)
      assert.deepEqual([lists, await state('east'), await state('west')], [3, 'online', 'offline'])
      assert.equal(writes.length, 2)
      assert.ok(
        writes.every(
          (w) => Object.keys(w).length === 1 && typeof w.operationId === 'string' && w.operationId.length > 0,
        ),
      )
      assert.notEqual(writes[0].operationId, writes[1].operationId)
      assert.ok(await reconnect.isDisabled())
      // Step the registered detail poll alone. Advancing ten seconds would
      // also trigger the workspace's independent list refresh.
      await page.evaluate(() => {
        const native = window.setTimeout.bind(window)
        window.detailPolls = []
        window.setTimeout = (fn, ms, ...args) => {
          if (ms !== 10000) return native(fn, ms, ...args)
          window.detailPolls.push(fn)
          return -window.detailPolls.length
        }
      })
      const poll = () =>
        page.evaluate(() => {
          if (window.detailPolls.length !== 1) throw new Error('Expected one scheduled status read')
          return window.detailPolls.shift()()
        })
      await button(row, '详情').click()
      const details = page.getByRole('dialog', { name: '连接详情', exact: true })
      await details.locator('.recovery-policy:enabled').waitFor()
      await page.waitForFunction(() => window.detailPolls.length === 1)
      assert.equal(lists, 3)
      status.operationId = 'operation-only'
      const [result, keys] = await Promise.all([
        page.waitForResponse(stem + '/status'),
        page.waitForResponse(stem + '/credentials'),
        poll(),
      ])
      assert.ok(result.ok() && keys.ok())
      await page.clock.runFor(300)
      assert.deepEqual([lists, await state('east'), await state('west')], [3, 'online', 'offline'])
      east.lastVerifiedAt = status.lastVerifiedAt = 100
      const [change, refresh] = await Promise.all([
        page.waitForResponse(stem + '/status'),
        page.waitForResponse(url),
        poll(),
      ])
      assert.ok(change.ok() && refresh.ok())
      await row.getByText(/上次验证/).waitFor()
      await page.clock.runFor(300)
      assert.deepEqual([lists, await state('east'), await state('west')], [5, 'online', 'offline'])
      assert.equal(writes.length, 2)
      assert.deepEqual([ctx.commandWrites, ctx.lifecycleWrites, ctx.interactionWrites], [[], [], []])
    },
    { holdVersions: () => true },
  ))
