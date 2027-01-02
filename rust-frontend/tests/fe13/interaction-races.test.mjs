import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const details = '**/west/threads/shared/interactions'
const answers = details + '/*/responses'
const approval = (key, tag) => ({
  key,
  method: 'item/commandExecution/requestApproval',
  title: '合成审批',
  command: 'fixture ' + tag,
  options: ['accept', 'decline'],
  submitted: false,
  contextVersion: tag.repeat(64),
})
const current = approval('same-request', 'a')
const replacement = approval('new-request', 'b')
const badge = (ctx) => ctx.sessionRow('项目 B').locator('.red-dot.big')
const dock = (ctx) => ctx.page.locator('.interaction-dock')
const action = (ctx, name) => dock(ctx).getByRole('button', { name, exact: true })
const card = (ctx, request) =>
  dock(ctx).locator('.interaction-banner-context').filter({ hasText: request.command })
function publish(ctx, request) {
  ctx.controls.windowFixtures.west = request ? [request] : []
  ctx.updateAttention(!!request, request?.key)
}
async function open(ctx) {
  ctx.page.setDefaultTimeout(12000)
  ctx.controls.windowFixtures = { east: [], west: [current] }
  await loginWorkspace(ctx)
  await badge(ctx).waitFor()
  await card(ctx, current).waitFor()
  await ctx.sessionRow('项目 B').locator('.thread-row').click()
  await ctx.page.locator('.chat-heading').getByText('项目 B', { exact: true }).waitFor()
  await ctx.controls.waitForLiveSelection('west', 'shared')
  await ctx.showSessionList()
  assert.ok(await badge(ctx).isVisible())
  await action(ctx, '同意本次').and(ctx.page.locator(':enabled')).waitFor()
  assert.deepEqual([ctx.commandWrites, ctx.windowWrites, ctx.interactionWrites], [[], [], []])
}

test('FE13.7 W18-660/754/760/822 simultaneous desktop and phone decisions keep one settlement and ignore both late replies', () =>
  withWorkspaceFixture((desktop) =>
    withWorkspaceFixture(
      async (phone) => {
        const clients = [desktop, phone]
        const release = Promise.withResolvers()
        const writes = []
        // This mock settles the first submitted operation. The second sees
        // the same signed request as already resolved before dispatch.
        const winner = []
        const ready = []
        await Promise.all(clients.map(open))
        for (const ctx of clients) {
          const arrived = Promise.withResolvers()
          ready.push(ctx.page.waitForRequest(answers), arrived.promise)
          await ctx.page.route(answers, async (route) => {
            const req = route.request()
            const body = req.postDataJSON()
            const accepted = !winner.length
            writes.push(body)
            if (accepted) winner.push(body.operationId)
            arrived.resolve()
            await release.promise
            await route.fulfill(
              accepted
                ? {
                    json: {
                      targetId: 'west',
                      threadId: 'shared',
                      operationId: body.operationId,
                      action: 'interaction',
                      state: 'confirmed',
                      reviewed: false,
                    },
                  }
                : {
                    status: 409,
                    json: {
                      code: 'INTERACTION_CHANGED',
                      phase: 'before_dispatch',
                      nextAction: 'correct',
                      detail: '此请求已处理',
                    },
                  },
            )
          })
        }
        try {
          await Promise.all([...ready, action(desktop, '同意本次').click(), action(phone, '拒绝').tap()])
          assert.equal(writes.length, 2)
          assert.deepEqual(writes.map((body) => body.choice).sort(), ['accept', 'decline'])
          assert.equal(new Set(writes.map((body) => body.operationId)).size, 2)
          assert.equal(winner.length, 1)
          for (const body of writes) {
            assert.equal(body.contextVersion, current.contextVersion)
            assert.equal(body.connectionEpoch, desktop.versions.west.epoch)
          }
          await Promise.all(
            clients.map(async (ctx) => {
              publish(ctx, null)
              await badge(ctx).waitFor({ state: 'detached' })
              await dock(ctx).waitFor({ state: 'detached' })
              publish(ctx, replacement)
              await badge(ctx).waitFor()
            }),
          )
          const replies = clients.map((ctx) => ctx.page.waitForResponse(answers))
          release.resolve()
          const receipts = await Promise.all(replies)
          assert.deepEqual(receipts.map((response) => response.status()).sort(), [200, 409])
          assert.equal((await receipts.find((response) => response.ok()).json()).operationId, winner[0])
          for (const ctx of clients) {
            await card(ctx, replacement).waitFor()
            assert.equal(await card(ctx, current).count(), 0)
            assert.ok(await badge(ctx).isVisible())
            assert.ok(await action(ctx, '同意本次').isEnabled())
            assert.deepEqual([ctx.windowWrites, ctx.commandWrites, ctx.interactionWrites], [[], [], []])
            publish(ctx, null)
            await badge(ctx).waitFor({ state: 'detached' })
            await dock(ctx).waitFor({ state: 'detached' })
          }
          assert.equal(writes.length, 2)
        } finally {
          release.resolve()
        }
      },
      { hasTouch: true, viewport: { width: 390, height: 820 } },
    ),
  ))

for (const mode of ['resolved at terminal', 'same key, new version']) {
  test('FE13.7 W18-759/760/761 one fresh read before a decision · ' + mode, () =>
    withWorkspaceFixture(async (ctx) => {
      await open(ctx)
      const { page, controls, windowWrites } = ctx
      const revised = mode === 'resolved at terminal' ? null : approval(current.key, 'c')
      const seen = []
      page.on('request', (req) => {
        if (req.url().endsWith('/responses')) seen.push(req.postDataJSON())
      })
      // The terminal changed its state after presentation. Deliberately
      // withhold the notification so only the submit-time GET sees it.
      await page.route(
        details,
        async (route) => {
          controls.windowFixtures.west = revised ? [revised] : []
          await route.fallback()
        },
        { times: 1 },
      )
      const [check] = await Promise.all([page.waitForResponse(details), action(ctx, '同意本次').click()])
      const data = await check.json()
      assert.deepEqual(
        data.pending.map((item) => item.contextVersion),
        revised ? [revised.contextVersion] : [],
      )
      if (revised) {
        await card(ctx, revised).waitFor()
        await dock(ctx)
          .getByText(/未发送，请按最新内容操作/)
          .waitFor()
        assert.equal(await card(ctx, current).count(), 0)
        assert.ok(await action(ctx, '拒绝').isEnabled())
        assert.deepEqual(seen, [])
        await Promise.all([page.waitForResponse(answers), action(ctx, '拒绝').click()])
        assert.equal(windowWrites.length, 1)
        assert.equal(windowWrites[0].body.choice, 'decline')
        assert.equal(windowWrites[0].body.contextVersion, revised.contextVersion)
      } else publish(ctx, null)
      await badge(ctx).waitFor({ state: 'detached' })
      await dock(ctx).waitFor({ state: 'detached' })
      assert.deepEqual(
        seen,
        windowWrites.map((item) => item.body),
      )
      assert.equal(seen.length, revised ? 1 : 0)
      assert.deepEqual(ctx.commandWrites, [])
    }),
  )
}
