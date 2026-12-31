import assert from 'node:assert/strict'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { prepare, button, draft } from './tasks/review/workspace.mjs'
import { sendLiveFrame } from './live-transcript.mjs'
import { setTimeout as delay } from 'node:timers/promises'
// Chromium only. Idle tasks include normal polling. The measurement excludes
// browser processes and other host work and is not a device-wide CPU metric.
const assets = process.argv[2] || 'dist'
const [desktop, phone] = [
  { width: 1360, height: 840 },
  { width: 390, height: 844 },
]
for (const viewport of [desktop, phone]) {
  const touch = viewport === phone
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, a, controls, reads } = ctx
      const errors = []
      page.on('pageerror', (error) => errors.push(error.name))
      Object.assign(a, { status: 'active', activeTurnId: 'turn', planRevision: 'f'.repeat(64) })
      const { input, path, scope, plan, writes, toggle } = await prepare(ctx)
      const nextFrame = () =>
        page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
      const cdp = await page.context().newCDPSession(page)
      await cdp.send('Performance.enable')
      const taskTime = async () =>
        (await cdp.send('Performance.getMetrics')).metrics.find((m) => m.name === 'TaskDuration').value
      await controls.waitForLiveSelection('east', 'shared')
      await nextFrame()
      const idle = reads.length
      let time = performance.now()
      const start = await taskTime()
      await delay(15000)
      const elapsed = (performance.now() - time) / 1000
      const busy = (await taskTime()) - start
      console.log(
        JSON.stringify({
          touch,
          assets,
          elapsed,
          taskPct: (busy / elapsed) * 100,
          reads: reads.length - idle,
          identity: reads.slice(idle).filter((n) => n.split('?')[0].endsWith('/auth/session')).length,
          paths: Array.from(new Set(reads.slice(idle).map((n) => n.split('?')[0].split('/').at(-1)))),
        }),
      )
      const steps = Array.from({ length: 400 }, (_, i) => ({
        step: 'FE' + String(i + 1).padStart(3, '0') + ' 操作与验证样例 ' + i,
        status: i < 180 ? 'completed' : i === 180 ? 'inProgress' : 'pending',
      }))
      let active = 180
      let details = 0
      await page.route(path + 'details?*', (route) => {
        assert.equal(route.request().method(), 'GET')
        details++
        return route.fulfill({ json: { ...scope, thread: a, plan: { turnId: 'turn', steps } } })
      })
      time = performance.now()
      await toggle[touch ? 'tap' : 'click']()
      const title = (n) => plan.getByText('当前阶段 ' + n, { exact: true })
      await title(181).waitFor()
      await nextFrame()
      const opened = performance.now() - time
      const rows = plan.getByLabel('本轮阶段').locator('li')
      assert.equal(await rows.count(), 400)
      assert.equal(await plan.locator('progress').getAttribute('max'), '400')
      const toggleTimes = await page.evaluate(async () => {
        const summary = document.querySelector('.plan-steps > details > summary')
        const times = []
        for (let round = 0; round < 10; round++) {
          const t = performance.now()
          summary.click()
          await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
          times.push(performance.now() - t)
        }
        return times
      })
      const updates = []
      const refresh = button(plan, '刷新')
      for (let i = 0; i < 10; i++) {
        steps[active++].status = 'completed'
        steps[active].status = 'inProgress'
        const t = performance.now()
        await refresh.evaluate((el) => el.click())
        await title(active + 1).waitFor()
        await nextFrame()
        updates.push(performance.now() - t)
      }
      assert.equal(details, 11)
      assert.equal(await rows.count(), 400)
      assert.equal(await plan.locator('[aria-current=step]').count(), 1)
      console.log(JSON.stringify({ touch, assets, opened, toggleTimes, updates, details }))
      await button(plan, '关闭工作计划').click()
      await plan.waitFor({ state: 'detached' })
      const execution = page.getByRole('switch', { name: '实时执行记录', exact: true })
      await execution.press('Space')
      await page.locator('.tool-content pre').getByText('完整合成输出', { exact: true }).waitFor()
      assert.ok(controls.liveSelection.activity)
      const activity = (output) => ({
        turnId: 'turn',
        items: [{ id: 'cmd', type: 'commandExecution', text: '合成命令', status: 'inProgress', output }],
      })
      const turn = { id: 'turn', status: 'inProgress', hasActivity: true }
      const fixed = {
        id: 'md',
        type: 'agentMessage',
        status: 'completed',
        text: '~~~js\nconst progress = true\n~~~',
      }
      const first = { id: 'reply', type: 'agentMessage', status: 'inProgress', text: '回复已开始 ' }
      sendLiveFrame(controls, true, [{ ...turn, items: [fixed, first] }], activity('第 0 项'))
      await page.getByText('第 0 项', { exact: true }).waitFor()
      const code = page.locator('.markdown-body pre code').first()
      await code.waitFor()
      const node = await code.elementHandle()
      const marker = reads.length
      time = performance.now()
      const frames = 200
      for (let i = 1; i <= frames; i++) {
        sendLiveFrame(
          controls,
          false,
          [{ ...turn, items: [{ ...first, text: undefined, delta: '阶段' + i + ' ' }] }],
          activity('第 ' + i + ' 项'),
        )
      }
      await page.getByText('第 200 项', { exact: true }).waitFor()
      await page.getByText('阶段200', { exact: false }).waitFor()
      await nextFrame()
      const total = performance.now() - time
      assert.equal(await input.inputValue(), draft)
      assert.deepEqual(writes, [])
      assert.deepEqual(errors, [])
      const sameCode = await node.evaluate((n) => n.isConnected)
      console.log(
        JSON.stringify({
          touch,
          assets,
          frames,
          total,
          sameCode,
          reads: reads.length - marker,
          writes: writes.length,
          errors,
        }),
      )
      assert.ok(sameCode)
      const text = await page.getByText('阶段200', { exact: false }).textContent()
      assert.deepEqual(
        text.match(/阶段[0-9]+/g),
        Array.from({ length: frames }, (_, i) => '阶段' + (i + 1)),
      )
      await cdp.detach()
    },
    { viewport, hasTouch: touch, assets },
  )
}
