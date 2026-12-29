import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const key = 'same-request'
const path = '**/west/threads/shared/interactions'
const button = (panel, name) => panel.getByRole('button', { name, exact: true })
const question = (text, version) => ({
  key,
  method: 'item/tool/requestUserInput',
  submitted: false,
  title: '问题',
  options: [],
  questions: [{ id: 'q', header: '选择', question: text, options: [{ label: '甲' }, { label: '乙' }] }],
  contextVersion: version.repeat(64),
})
async function publish(ctx, request) {
  const revision = ctx.versions.west.revision + 1
  const index = ctx.page.waitForResponse(
    async (response) =>
      response.url().endsWith('/west/pending') &&
      response.ok() &&
      (await response.json()).revision === revision,
  )
  ctx.controls.windowFixtures.west = request ? [request] : []
  ctx.updateAttention(!!request, key)
  const data = await (await index).json()
  assert.ok(data.complete)
  assert.deepEqual(
    data.items.flatMap((row) => row.pendingKeys),
    request ? [key] : [],
  )
}
for (const mode of ['confirmed', 'coalesced', 'inline', 'manually hidden']) {
  const inline = mode === 'inline'
  const coalesced = inline || mode === 'coalesced'
  test(
    'FE13.7 W18-649/689/754/760 a receipt retires one version and a local hide waits for explicit reopening · ' +
      mode,
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, controls, sessionRow } = ctx
          page.setDefaultTimeout(11000)
          const first = question('第一次选择', 'a')
          const second = question('第二次选择', 'b')
          controls.windowFixtures = { east: [], west: [first] }
          await loginWorkspace(ctx)
          const badge = sessionRow('项目 B').locator('.red-dot.big')
          if (inline) await sessionRow('项目 B').locator('.thread-row').click()
          const dock = page.locator(inline ? '.reader-inline-interaction .request-card' : '.interaction-dock')
          await badge.waitFor()
          await dock.getByText(first.questions[0].question, { exact: true }).waitFor()
          const writes = []
          const release = Promise.withResolvers()
          const post = path + '/' + key + '/responses'
          await page.route(post, async (route) => {
            const body = route.request().postDataJSON()
            writes.push(body)
            await release.promise
            await route.fulfill({
              json: {
                targetId: 'west',
                threadId: 'shared',
                operationId: body.operationId,
                action: 'interaction',
                state: 'confirmed',
                reviewed: false,
              },
            })
          })
          try {
            if (mode === 'manually hidden') {
              await button(dock, '关闭待处理交互').click()
              await dock.waitFor({ state: 'detached' })
              await publish(ctx, first)
              assert.ok(await badge.isVisible())
              assert.equal(await dock.count(), 0)
              await publish(ctx, null)
              await badge.waitFor({ state: 'detached' })
            } else {
              if (!inline) await button(dock, '查看').click()
              const receipt = page.waitForResponse(post)
              await Promise.all([page.waitForRequest(post), button(dock, '甲').click()])
              if (!inline) await dock.waitFor({ state: 'detached' })
              if (coalesced) await publish(ctx, second)
              else {
                await publish(ctx, null)
                await badge.waitFor({ state: 'detached' })
              }
              release.resolve()
              await receipt
            }
            if (!coalesced) await publish(ctx, second)
            await badge.waitFor()
            if (mode === 'manually hidden') {
              assert.equal(await dock.count(), 0)
              await button(page, '快捷处理 项目 B').click()
            }
            await dock.getByText(second.questions[0].question, { exact: true }).waitFor()
            assert.equal(await dock.getByText(first.questions[0].question, { exact: true }).count(), 0)
            assert.equal(writes.length, mode === 'manually hidden' ? 0 : 1)
            if (!inline) await button(dock, '查看').click()
            await Promise.all([
              page.waitForResponse(post),
              button(dock, '乙')
                .click()
                .then(() => release.resolve()),
            ])
            assert.deepEqual(
              writes.map(({ contextVersion, answers }) => [contextVersion, answers]),
              [
                ...(mode === 'manually hidden' ? [] : [[first.contextVersion, { q: ['甲'] }]]),
                [second.contextVersion, { q: ['乙'] }],
              ],
            )
            assert.equal(new Set(writes.map((body) => body.operationId)).size, writes.length)
            await publish(ctx, null)
            await dock.waitFor({ state: 'detached' })
            await badge.waitFor({ state: 'detached' })
          } finally {
            release.resolve()
          }
        },
        inline ? { personal: { revision: 1, settings: { autoInteractionPopup: false } } } : {},
      ),
  )
}

test('FE13.7 W18-649/754 one complete read after inline confirmation, then wait for a newer index', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, controls } = ctx
      page.setDefaultTimeout(10000)
      const first = question('第一次选择', 'a')
      const second = question('第二次选择', 'b')
      controls.windowFixtures = { east: [], west: [first] }
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 B').locator('.thread-row').click()
      const row = page.locator('.inline-interaction .request-card')
      const writes = []
      const post = path + '/' + key + '/responses'
      await page.route(post, (route) => {
        const body = route.request().postDataJSON()
        writes.push(body)
        return route.fulfill({
          json: {
            targetId: 'west',
            threadId: 'shared',
            operationId: body.operationId,
            action: 'interaction',
            state: 'confirmed',
            reviewed: false,
          },
        })
      })
      await Promise.all([page.waitForResponse(post), button(row, '甲').click()])
      await row.waitFor({ state: 'detached' })
      const reads = []
      page.on('request', (req) => {
        if (req.url().endsWith('/west/threads/shared/interactions')) reads.push(req.method())
      })
      const checked = await page.waitForResponse(path)
      assert.equal((await checked.json()).pending[0].contextVersion, first.contextVersion)
      // Hold the unchanged complete index past a second 3 s poll interval.
      await page.waitForTimeout(3450)
      assert.deepEqual(reads, ['GET'])
      assert.equal(await row.count(), 0)
      await publish(ctx, second)
      await row.getByText(second.questions[0].question, { exact: true }).waitFor()
      assert.equal(writes.length, 1)
      assert.equal(writes[0].contextVersion, first.contextVersion)
      assert.deepEqual(writes[0].answers, { q: ['甲'] })
    },
    { personal: { revision: 1, settings: { autoInteractionPopup: false } } },
  ))
