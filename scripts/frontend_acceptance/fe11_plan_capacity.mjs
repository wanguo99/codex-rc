// Browser consumption of a valid, fully populated synthetic H088 result.
// Server validation and rejection of excessive reports are separate tests.
import assert from 'node:assert/strict'
import test from 'node:test'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const sequence = Array.from({ length: 500 }, (_, i) => i + 1)
const steps = sequence.map((number) => ({
  step: ('Phase ' + number + ' ').padEnd(number === 250 ? 4096 : number === 500 ? 688 : 392, '程'),
  status: number < 250 ? 'completed' : number === 250 || number === 301 ? 'inProgress' : 'pending',
}))
const previous = sequence
  .slice(0, 250)
  .map((number) => ({ step: 'Archive ' + number, status: number === 250 ? 'inProgress' : 'completed' }))
const order = {
  reverse: sequence.toReversed(),
  unfinished: [250, 301, ...sequence.filter((n) => n > 250 && n !== 301), ...sequence.slice(0, 249)],
  forward: sequence,
}

async function verifyRows(list, sort, folded) {
  const result = await list.evaluate((list, steps) => {
    const rows = Array.from(list.children)
    return {
      numbers: rows.map((r) => r.value),
      current: rows.filter((r) => r.getAttribute('aria-current') === 'step').map((r) => r.value),
      folded: rows.filter((r) => !r.querySelector('details').open).map((r) => r.value),
      count: rows.filter((r) => r.querySelector('span').textContent === '✓').length,
      complete: rows.every(
        (r) =>
          r.querySelector('strong').textContent === '阶段 ' + r.value &&
          r.querySelector('p').textContent === steps[r.value - 1].step &&
          r.querySelector('small').textContent ===
            (r.value === 250
              ? '进行中'
              : r.value === 301
                ? '上次进行中'
                : r.value < 250
                  ? '已完成'
                  : '待开始') &&
          r.querySelector('span').textContent === (r.value < 250 ? '✓' : '') &&
          r.classList.contains('done') === r.value < 250,
      ),
      length: rows.reduce((sum, r) => sum + r.querySelector('p').textContent.length, 0),
    }
  }, steps)
  assert.deepEqual(result.numbers, order[sort])
  assert.deepEqual(result.current, [250])
  assert.deepEqual(result.folded, folded)
  assert.equal(result.count, 249)
  assert.ok(result.complete)
  assert.equal(result.length, 200000)
}

for (const mobile of [false, true]) {
  test(
    [
      'W19-108 W19-109 W19-112 W19-114 W19-117',
      engine,
      mobile ? 'touch' : 'desktop',
      '500 stages at 200000 characters keep turn, position and independent expansion',
    ].join(' · '),
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, a, versions, sessionRow } = ctx
          page.setDefaultTimeout(12000)
          ctx.updateAttention(false, undefined, false)
          Object.assign(a, { status: 'active', activeTurnId: 'first', planRevision: '1'.repeat(64) })
          const request = '**/targets/east/threads/shared/details?section=plan'
          const lastPlan = { turnId: 'archived', steps: previous }
          const plan = { turnId: 'first', steps }
          let reads = 0
          await page.route(request, (route) => {
            assert.equal(route.request().method(), 'GET')
            reads++
            return route.fulfill({
              json: {
                targetId: 'east',
                threadId: a.id,
                epoch: versions.east.epoch,
                thread: a,
                plan,
                lastPlan,
              },
            })
          })
          const press = (element) => (mobile ? element.tap() : element.click())
          await loginWorkspace(ctx)
          await press(sessionRow('项目 A').locator('.thread-row'))
          const input = page.getByLabel('会话消息输入', { exact: true })
          const draft = 'Local draft while reading'
          await input.fill(draft)
          await press(page.locator('.chat-header').getByRole('button', { name: '工作计划', exact: true }))
          const panel = page.getByRole('dialog', { name: '工作计划', exact: true })
          const active = panel.locator('ol[aria-label="本轮阶段"]')
          const past = panel.locator('ol[aria-label="上次阶段"]')
          const status = panel.getByText('已完成 249 / 500', { exact: true })
          const row = (list) => list.locator('li[value="250"]')
          await status.waitFor()
          await panel.getByText('当前阶段 250', { exact: true }).waitFor()
          assert.ok(await active.isVisible())
          assert.equal(await past.isVisible(), false)
          await verifyRows(active, 'reverse', [])
          const excerpt = panel.locator('.plan-excerpt summary')
          const metrics = () =>
            excerpt.locator('.task-text').evaluate((el) => ({
              height: el.clientHeight,
              line: parseFloat(getComputedStyle(el).lineHeight),
              length: el.textContent.length,
              wide: el.scrollWidth > el.clientWidth,
            }))
          const initial = await metrics()
          assert.equal(initial.length, 4096)
          assert.ok(initial.height > 0 && initial.height <= initial.line + 1 && initial.wide)
          await press(excerpt)
          assert.ok((await metrics()).height > initial.height)
          await press(excerpt)
          assert.deepEqual(await metrics(), initial)
          await press(row(active).locator('summary'))
          assert.equal(await row(active).locator('p').isVisible(), false)
          await press(panel.locator('.plan-steps > details > summary').filter({ hasText: '上次阶段' }))
          await past.waitFor()
          assert.equal(await past.locator('[aria-current=step]').count(), 0)
          assert.equal(await row(past).locator('p').innerText(), 'Archive 250')
          const select = panel.getByRole('combobox', { name: '计划阶段顺序' })
          for (const value of ['unfinished', 'forward', 'reverse']) {
            await select.selectOption(value)
            await select.and(panel.locator(':enabled')).waitFor()
            assert.equal(await select.inputValue(), value)
            await verifyRows(active, value, [250])
            assert.ok(await row(past).locator('p').isVisible())
          }
          await press(row(past).locator('summary'))
          await press(row(active).locator('summary'))
          assert.equal(await row(past).locator('p').isVisible(), false)
          assert.ok(await row(active).locator('p').isVisible())
          await verifyRows(active, 'reverse', [])
          assert.ok(
            await panel
              .locator('.progress-body')
              .evaluate((el) => el.scrollWidth <= el.clientWidth + 1 && !window.scrollY),
          )
          assert.equal(reads, 1)
          // Simulate a new active turn while the snapshot still contains the last turn's plan.
          Object.assign(a, { activeTurnId: 'second', planRevision: '2'.repeat(64) })
          versions.east.revision++
          const [response] = await Promise.all([page.waitForResponse(request), ctx.publish()])
          const received = await response.json()
          assert.equal(received.thread.activeTurnId, 'second')
          assert.equal(received.plan.turnId, 'first')
          await active.waitFor({ state: 'detached' })
          assert.equal(await status.count(), 0)
          assert.equal(await panel.locator('[aria-current=step]').count(), 0)
          assert.equal(await input.inputValue(), draft)
          assert.equal(reads, 2)
          for (const writes of [ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites])
            assert.equal(writes.length, 0)
        },
        mobile ? { viewport: { width: 375, height: 812 }, hasTouch: true } : {},
      ),
  )
}
