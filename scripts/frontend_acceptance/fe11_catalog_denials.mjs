// A synthetic target denies one current read. Hold later authorization until the immediate state is observed.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

for (const [id, endpoint] of [
  ['W08-033', 'active-threads'],
  ['W08-034', 'threads'],
  ['W08-035', 'pending'],
  ['W08-066', 'continuation'],
]) {
  for (const status of [403, 404]) {
    test(id + ' ' + endpoint + ' denial ' + status + ' isolates west while east has the same native ID', () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, sessionRow } = ctx
          page.setDefaultTimeout(8000)
          ctx.updateAttention(false, undefined, false)
          await loginWorkspace(ctx)
          const button = (name) => page.getByRole('button', { name, exact: typeof name === 'string' })
          const input = page.getByLabel('会话消息输入', { exact: true })
          const saved = () => page.evaluate(() => history.state?.codexRcOpenSession?.target ?? null)
          async function select(title) {
            await sessionRow(title).locator('.thread-row').click()
            await page.locator('.chat-heading').getByText(title, { exact: true }).waitFor()
            await input.waitFor()
          }
          async function ready(target) {
            await page.waitForFunction(
              () => document.querySelector('[aria-label="会话消息输入"]')?.disabled === false,
            )
            await page.waitForFunction(
              (target) => history.state?.codexRcOpenSession?.target === target,
              target,
            )
          }
          async function open(title, target) {
            await select(title)
            await ready(target)
          }
          await open('项目 A', 'east')
          await input.fill('peer editor')
          assert.equal(await input.inputValue(), 'peer editor')
          await open('项目 B', 'west')
          await input.fill('revoked editor')
          assert.equal(await saved(), 'west')
          assert.equal(await input.inputValue(), 'revoked editor')
          const later = Promise.withResolvers()
          const requests = []
          const matches = (req) => {
            const url = new URL(req.url())
            const key = endpoint === 'continuation' ? 'threads' : endpoint
            return (
              url.pathname === '/api/v2/targets/west/' + key &&
              url.searchParams.has('cursor') === (endpoint === 'continuation')
            )
          }
          await page.route('**/api/v2/targets', async (route) => {
            if (requests.length) await later.promise
            await route.fallback()
          })
          await page.route('**/api/v2/targets/west/**', async (route) => {
            const req = route.request()
            if (!matches(req) || requests.length) return route.fallback()
            requests.push(req.method())
            await route.fulfill({ status, json: { detail: 'synthetic denial', code: 'HTTP_' + status } })
          })
          try {
            const seen = page.waitForResponse((res) => matches(res.request()) && res.status() === status)
            if (endpoint === 'continuation') await button(/加载更多会话/).click()
            else await button('扫描会话').click()
            await seen
            await sessionRow('项目 B').waitFor({ state: 'detached' })
            assert.deepEqual(requests, ['GET'])
            assert.equal(await sessionRow('项目 B').count(), 0)
            assert.equal(await sessionRow('项目 A').count(), 1)
            assert.equal(await input.count(), 0)
            assert.equal(await saved(), null)
            // Reproduce an immediate read just after the title changes, before scoped
            // control has returned. Do not use the draft contents as a wait condition.
            const gate = Promise.withResolvers()
            const path = '**/targets/east/threads/shared/control'
            await page.route(
              path,
              async (route) => {
                await gate.promise
                await route.fallback()
              },
              { times: 1 },
            )
            later.resolve()
            try {
              const control = page.waitForRequest(path)
              await select('项目 A')
              assert.equal((await control).method(), 'GET')
              assert.equal(await input.isDisabled(), true)
              assert.equal(await input.inputValue(), '')
            } finally {
              gate.resolve()
            }
            await ready('east')
            assert.equal(await input.isEnabled(), true)
            assert.equal(await input.inputValue(), 'peer editor')
          } finally {
            later.resolve()
          }
          await button('扫描会话').click()
          await sessionRow('项目 B').waitFor()
          await open('项目 B', 'west')
          assert.equal(await input.inputValue(), '')
          assert.equal(await page.getByRole('button', { name: '恢复上次草稿', exact: true }).count(), 0)
          await open('项目 A', 'east')
          assert.equal(await input.inputValue(), 'peer editor')
          assert.deepEqual([ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites], [[], [], []])
        },
        { holdVersions: () => true },
      ),
    )
  }
}
