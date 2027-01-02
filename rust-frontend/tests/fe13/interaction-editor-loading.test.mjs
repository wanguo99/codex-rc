import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const inline = '**/assets/InteractionCenter-*.js'
const version = 'a'.repeat(64)
const path = '/targets/west/threads/shared/interactions'
const untouched = (ctx) =>
  assert.deepEqual([ctx.windowWrites, ctx.interactionWrites, ctx.commandWrites], [[], [], []])

async function open(ctx) {
  const { page, controls } = ctx
  page.setDefaultTimeout(9000)
  controls.windowFixtures = {
    east: [],
    west: [
      {
        key: 'same-request',
        method: 'item/tool/requestUserInput',
        title: 'Codex 提问',
        submitted: false,
        blocking: true,
        contextVersion: version,
        options: [],
        questions: [
          { id: 'colour', header: '选择', question: '合成颜色', options: [{ label: '蓝' }, { label: '绿' }] },
        ],
      },
    ],
  }
  const loads = []
  page.on('request', (r) => {
    const match = /\/assets\/(QuestionEditor|InteractionCenter)-[^/]+\.js$/.exec(r.url())
    if (match) loads.push(match[1])
  })
  await loginWorkspace(ctx)
  assert.deepEqual(loads, [])
  return loads
}

async function answer(ctx, card) {
  const { page, versions, windowWrites } = ctx
  const green = card.getByRole('button', { name: '绿', exact: true })
  assert.equal(await card.locator('.option').count(), 2)
  assert.ok(await green.isEnabled())
  untouched(ctx)
  const submitted = page.waitForResponse('**' + path + '/same-request/responses')
  await green.click()
  const response = await submitted
  assert.equal(response.request().method(), 'POST')
  const receipt = await response.json()
  assert.equal(receipt.state, 'confirmed')
  await card.waitFor({ state: 'detached' })
  assert.equal(windowWrites.length, 1)
  const { target, key, body } = windowWrites[0]
  assert.deepEqual(
    [target, key, body.connectionEpoch, body.contextVersion],
    ['west', 'same-request', versions.west.epoch, version],
  )
  assert.deepEqual(body.answers, { colour: ['绿'] })
  assert.ok(body.operationId)
  assert.equal(body.operationId, receipt.operationId)
  assert.deepEqual([ctx.interactionWrites, ctx.commandWrites], [[], []])
}

// First touch must expose an enabled control without fetching another editor.
test('FE13.14 W18-288/356 first touch focuses a synchronous choice group and only the chosen answer is posted', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const loads = await open(ctx)
      const dock = ctx.page.locator('.interaction-window-stack')
      await dock.locator('.interaction-banner-main').tap()
      const card = dock.locator('.request-card')
      const group = card.getByRole('group', { name: '合成颜色', exact: true })
      await group.waitFor()
      assert.ok(await group.evaluate((el) => document.activeElement === el))
      assert.deepEqual(loads, [])
      await answer(ctx, card)
      assert.deepEqual(loads, [])
    },
    { hasTouch: true, viewport: { width: 390, height: 844 } },
  ))

// Only the optional inline panel still has a deferred module boundary.
for (const mode of ['ready', 'withdraw', 'failure']) {
  test('FE13.14 W18-370 inline question stays inert during deferred loading · ' + mode, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page, controls, sessionRow } = ctx
        const gate = Promise.withResolvers()
        await page.route(inline, async (route) => {
          await gate.promise
          if (mode === 'failure') return route.abort()
          return route.continue()
        })
        try {
          const loads = await open(ctx)
          const panel = page.locator('.reader-inline-interaction')
          const pending = panel.getByRole('status').filter({ hasText: '正在核对请求…' })
          const card = panel.locator('.request-card')
          const reads = () => ctx.reads.filter((p) => p.endsWith(path)).length
          await Promise.all([
            page.waitForRequest(inline),
            sessionRow('项目 B').locator('.thread-row').click(),
          ])
          await pending.waitFor()
          assert.equal(await card.count(), 0)
          assert.equal(await panel.locator('button:enabled,input:enabled').count(), 0)
          assert.equal(reads(), 0)
          untouched(ctx)
          if (mode === 'withdraw') {
            const revision = ctx.versions.west.revision + 1
            const removed = page.waitForResponse(
              async (response) =>
                response.url().endsWith('/west/pending') &&
                response.ok() &&
                (await response.json()).revision === revision,
            )
            controls.windowFixtures.west = []
            ctx.updateAttention(false)
            const index = await (await removed).json()
            assert.ok(index.complete)
            assert.deepEqual(index.items, [])
            await pending.waitFor({ state: 'detached' })
          }
          const loaded =
            mode === 'failure'
              ? page.waitForEvent('requestfailed', (r) => r.url().includes('/assets/InteractionCenter-'))
              : page.waitForResponse(inline).then((r) => r.finished())
          gate.resolve()
          await loaded
          await pending.waitFor({ state: 'detached' })
          if (mode === 'ready') {
            await card.getByText('合成颜色', { exact: true }).waitFor()
            assert.equal(reads(), 1)
            await answer(ctx, card)
          } else {
            if (mode === 'failure')
              await panel
                .getByRole('alert')
                .filter({ hasText: '待处理交互加载失败，请刷新页面后重试。' })
                .waitFor()
            await page.evaluate(
              () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
            )
            assert.equal(reads(), 0)
            assert.equal(await page.locator('.request-card, .question').count(), 0)
            assert.equal(await panel.locator('button:enabled,input:enabled').count(), 0)
            untouched(ctx)
          }
          assert.deepEqual(loads, ['InteractionCenter'])
        } finally {
          gate.resolve()
        }
      },
      { personal: { revision: 1, settings: { autoInteractionPopup: false } } },
    ),
  )
}
