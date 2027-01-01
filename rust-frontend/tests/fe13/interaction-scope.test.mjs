import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const base = '/api/v2/targets/west'
const detail = base + '/threads/shared/interactions'
const answer = detail + '/same-request/responses'
const request = (tag) => ({
  method: 'item/commandExecution/requestApproval',
  key: 'same-request',
  command: 'fixture ' + tag,
  options: ['accept', 'decline'],
  submitted: false,
  title: '合成审批',
  contextVersion: tag.repeat(64),
})
const button = (section, name) => section.getByRole('button', { name, exact: true })
async function mount(ctx) {
  const { page, controls } = ctx
  page.setDefaultTimeout(11000)
  const initial = request('d')
  const posts = []
  page.on('request', (req) => {
    if (req.method() === 'POST' && req.url().endsWith('/responses')) posts.push(req.postDataJSON())
  })
  controls.windowFixtures = { east: [], west: [initial] }
  await loginWorkspace(ctx)
  const panel = page.locator('.interaction-dock')
  const accept = button(panel, '同意本次')
  const deny = button(panel, '拒绝')
  const badge = ctx.sessionRow('项目 B').locator('.red-dot.big')
  await badge.waitFor()
  await accept.and(page.locator(':enabled')).waitFor()
  assert.deepEqual(posts, [])
  return { accept, deny, posts, panel, badge, initial }
}

test('FE13.7 W18-651/816 expired login during preflight retires the old card without submitting', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, controls } = ctx
    const { accept, panel, posts } = await mount(ctx)
    controls.expireOnRead = detail
    const [response] = await Promise.all([page.waitForResponse('**' + detail), accept.click()])
    assert.equal(response.status(), 401)
    await button(page, '登录').waitFor()
    assert.equal(await panel.count(), 0)
    assert.equal(await page.locator('.request-card').count(), 0)
    assert.deepEqual([posts, ctx.windowWrites, ctx.commandWrites], [[], [], []])
  }))

for (const mode of ['access denied', 'replacement account', 'disconnected']) {
  test('FE13.7 W18-652/712/754/759/819 stale approval read cannot cross an invalidated scope · ' + mode, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, targets, controls, preferences, versions } = ctx
      const { accept, deny, panel, posts, initial } = await mount(ctx)
      const original = versions.west.epoch
      const target = targets.find((row) => row.id === 'west')
      const gate = Promise.withResolvers()
      const returned = Promise.withResolvers()
      const denied = '**' + base + '/pending'
      await page.route(
        '**' + detail,
        async (route) => {
          await gate.promise
          try {
            await route.fulfill({
              json: {
                targetId: 'west',
                threadId: 'shared',
                epoch: original,
                needsAttention: true,
                pending: [initial],
                attached: true,
                pendingUncertain: false,
              },
            })
          } finally {
            returned.resolve()
          }
        },
        { times: 1 },
      )
      try {
        await Promise.all([page.waitForRequest('**' + detail), accept.click()])
        await panel.waitFor({ state: 'detached' })
        if (mode === 'access denied') {
          await page.route(denied, (route) =>
            route.fulfill({ status: 403, json: { code: 'HTTP_403', detail: 'fixture' } }),
          )
          const check = page.waitForResponse((r) => r.url().endsWith(base + '/pending') && r.status() === 403)
          versions.west.revision++
          ctx.publish()
          await check
          await ctx.sessionRow('项目 B').waitFor({ state: 'detached' })
        } else if (mode === 'disconnected') {
          const lost = page.waitForResponse(
            async (r) =>
              r.url().endsWith('/api/v2/targets') &&
              (await r.json()).items.some((item) => item.id === 'west' && item.connectionState === 'offline'),
          )
          target.connectionState = 'offline'
          versions.west.revision++
          ctx.publish()
          await lost
        } else {
          preferences.west.scope = 'f'.repeat(64)
          versions.west.preferencesRevision = 1
        }
        const revision = versions.west.revision + 1
        const next = 'restored-west'
        const index = page.waitForResponse(
          async (r) => r.url().endsWith(base + '/pending') && r.ok() && (await r.json()).epoch === next,
        )
        if (mode === 'access denied') await page.unroute(denied)
        target.connectionState = 'online'
        versions.west.epoch = next
        versions.west.revision = revision
        const fresh = request('e')
        controls.windowFixtures.west = [fresh]
        ctx.publish()
        await index
        gate.resolve()
        await returned.promise
        await panel.locator('.interaction-banner-context').filter({ hasText: fresh.command }).waitFor()
        await deny.and(page.locator(':enabled')).waitFor()
        assert.equal(await panel.getByText(initial.command, { exact: true }).count(), 0)
        assert.deepEqual(posts, [])
        await Promise.all([page.waitForResponse('**' + answer), deny.click()])
        await panel.waitFor({ state: 'detached' })
        assert.equal(posts.length, 1)
        assert.equal(posts[0].choice, 'decline')
        assert.equal(posts[0].contextVersion, fresh.contextVersion)
        assert.equal(posts[0].connectionEpoch, next)
        assert.deepEqual(ctx.commandWrites, [])
      } finally {
        gate.resolve()
      }
    }),
  )
}
