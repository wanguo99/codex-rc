// Compare the same successful cold and warm menu open against two local dist trees.
// The artificial delay applies once to each JS/CSS response, never to the API.
import assert from 'node:assert/strict'
import { performance } from 'node:perf_hooks'
import { resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

const [prior] = process.argv.slice(2)
assert.ok(prior, 'Pass a local dist directory from the prior frontend build')
const assets = [resolve(prior), fileURLToPath(new URL('../dist', import.meta.url))]

async function measure(index, ms, iteration) {
  await withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      page.setDefaultTimeout(7000)
      ctx.updateAttention(false, undefined, false)
      const requests = []
      await page.route(/\/assets\/SessionManagement-[^/]+\.(css|js)$/, async (route) => {
        const extension = new URL(route.request().url()).pathname.split('.').at(-1)
        requests.push({ extension, started: performance.now() })
        if (ms) await delay(ms)
        await route.continue()
      })
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').locator('.thread-row').click()
      const editor = page.getByLabel('会话消息输入')
      await editor.fill('未发送')
      const trigger = page.getByRole('button', { name: '当前会话更多操作', exact: true })
      const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
      assert.equal(requests.length, 0)
      async function open() {
        await trigger.focus()
        const start = performance.now()
        await trigger.press('Enter')
        await menu.waitFor()
        const elapsed = performance.now() - start
        await page.keyboard.press('Escape')
        await menu.waitFor({ state: 'detached' })
        assert.equal(await editor.inputValue(), '未发送')
        assert.deepEqual(requests.map((item) => item.extension).sort(), ['css', 'js'])
        assert.deepEqual([ctx.commandWrites, ctx.lifecycleWrites, ctx.interactionWrites], [[], [], []])
        return Math.round(elapsed)
      }
      const cold = await open()
      const warm = await open()
      const start = (ext) => requests.find((r) => r.extension === ext).started
      const gap = Math.round(start('js') - start('css'))
      console.log(JSON.stringify({ engine, index, ms, iteration, cold, warm, gap }))
    },
    { assets: assets[index] },
  )
}

for (const iteration of [1, 2, 3])
  for (const ms of [0, 120])
    for (const index of iteration % 2 ? [0, 1] : [1, 0]) await measure(index, ms, iteration)
