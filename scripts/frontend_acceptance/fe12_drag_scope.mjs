// Supplement W09-251 without changing its original fixture or expected results.
import test from 'node:test'
import assert from 'node:assert/strict'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const frames = (p) =>
  p.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
const changes = {
  'W09-251': async ({ page }) => {
    const sort = page.getByLabel('会话排序', { exact: true })
    const mode = (await sort.inputValue()) === 'title-asc' ? 'title-desc' : 'title-asc'
    await sort.selectOption(mode)
    return async () => assert.equal(await sort.inputValue(), mode)
  },
  'W09-122': async ({ statusFilter }) => {
    await statusFilter.selectOption('loaded')
    return async () => assert.equal(await statusFilter.inputValue(), 'loaded')
  },
  'W09-123': async ({ deviceFilter }) => {
    await deviceFilter.selectOption('east')
    return async () => assert.equal(await deviceFilter.inputValue(), 'east')
  },
  'W09-124': async ({ page }) => {
    const query = page.locator('input[aria-label="搜索会话"]')
    const applied = page.waitForResponse(
      (r) =>
        new URL(r.url()).pathname.endsWith('/east/threads') &&
        new URL(r.url()).searchParams.get('search') === '项目',
    )
    await query.fill('项目')
    await query.press('Enter')
    assert.equal((await applied).status(), 200)
    return async () => assert.equal(await query.inputValue(), '项目')
  },
  'W09-125': async ({ page }) => {
    await button(page, '批量管理').press('Enter')
    await button(page, '关闭批量管理').waitFor()
    return async () => assert.equal(await button(page, '关闭批量管理').getAttribute('aria-pressed'), 'true')
  },
}
for (const [id, change] of Object.entries(changes)) {
  for (const phase of ['armed', 'moving']) {
    test(id + ' ' + phase + ' pointer loses its reorder target before release', () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, sessionRow, sessionOrderWrites, preferenceWrites } = ctx
        page.setDefaultTimeout(6000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        if (id === 'W09-124') await button(page, '搜索会话').click()
        const sort = page.getByLabel('会话排序', { exact: true })
        const previous = await sort.inputValue()
        const row = sessionRow('项目 A').locator('.thread-row.row-reorderable')
        const ghost = page.locator('.drag-preview')
        const residual = page.locator(
          '.drag-preview,.sorting-rows,[data-drag-slot],[data-session-key][style*="order:"],.session-dragging',
        )
        const box = await row.boundingBox()
        await row.evaluate((el) => {
          window.held = { el, up: 0, clicked: 0 }
          el.addEventListener('pointerdown', (e) => (window.held.id = e.pointerId), { once: true })
          el.addEventListener('click', () => window.held.clicked++)
          document.addEventListener('pointerup', () => window.held.up++, true)
        })
        await page.mouse.move(box.x + 10, box.y + 10)
        await page.mouse.down()
        assert.deepEqual(await page.evaluate(() => [held.el.hasPointerCapture(held.id), held.up]), [true, 0])
        if (phase === 'moving') {
          await page.mouse.move(box.x + 10, box.y + box.height)
          await ghost.waitFor()
        }
        assert.equal(await ghost.count(), Number(phase === 'moving'))
        const active = await change(ctx)
        await active()
        await frames(page)
        const after = await page.evaluate(() => [held.el.isConnected, held.up])
        const prior = await residual.count()
        const target = await sessionRow('辅助项目').locator('.thread-row').boundingBox()
        await page.mouse.move(target.x + 20, target.y + target.height / 2)
        await frames(page)
        const later = await residual.count()
        await page.mouse.up()
        await frames(page)
        const end = await residual.count()
        const signals = await page.evaluate(() => [
          held.up,
          held.clicked,
          document.querySelectorAll('.thread-row[aria-current="true"]').length,
          document.querySelectorAll('.batch-row-check input:checked').length,
        ])
        console.log(
          id,
          phase,
          '[connected,up], residue, [up,click,selected,checked]',
          JSON.stringify([after, [prior, later, end], signals]),
        )
        assert.equal(after[1], 0)
        assert.deepEqual([prior, later, end], [0, 0, 0])
        assert.equal(signals[0], 1)
        await active()
        if (id !== 'W09-251') assert.equal(await sort.inputValue(), previous)
        assert.deepEqual([sessionOrderWrites, preferenceWrites], [[], []])
        // A cancelled press must not become an activation, even if the old button survived.
        assert.deepEqual(signals, [1, 0, 0, 0])
        // The guard should not swallow a new user action.
        if (id === 'W09-125') {
          await sessionRow('项目 A').locator('.thread-row').click()
          await sessionRow('项目 A').locator('.batch-row-check input:checked').waitFor()
          assert.equal(await page.locator('.batch-row-check input:checked').count(), 1)
        } else {
          await sessionRow('项目 A').locator('.thread-row').click()
          await page.locator('.chat-heading h2').filter({ hasText: '项目 A' }).waitFor()
          assert.equal(await sessionRow('项目 A').locator('.thread-row').getAttribute('aria-current'), 'true')
        }
      }),
    )
  }
}
