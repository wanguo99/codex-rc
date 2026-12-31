import assert from 'node:assert/strict'
import test from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const known = {
  key: 'same-request',
  title: '合成问题',
  method: 'item/tool/requestUserInput',
  blocking: true,
  options: [],
  questions: [{ id: 'q', header: '名称', question: '请保留这份草稿', isOther: true }],
  submitted: false,
  contextVersion: 'a'.repeat(64),
}
const added = {
  key: 'incoming',
  title: '流中审批',
  method: 'item/commandExecution/requestApproval',
  options: ['accept', 'decline'],
  reason: '合成预览',
  command: 'echo fixture',
  cwd: '/fixture/project',
  contextIncomplete: false,
  submitted: false,
  contextVersion: 'b'.repeat(64),
}
const button = (root, name) => root.getByRole('button', { name, exact: true })
const path = '/west/threads/shared/interactions'

for (const inline of [true, false])
  for (const outcome of ['confirmed', 'withdrawn']) {
    test(
      'W18-643/660/821 adding a sibling preserves an earlier draft · ' +
        outcome +
        (inline ? ' inline' : ' dock'),
      (t) =>
        withWorkspaceFixture(
          async (ctx) => {
            const { page, controls, versions, publish } = ctx
            page.setDefaultTimeout(8000)
            controls.windowFixtures = { east: [], west: [known] }
            await loginWorkspace(ctx)
            if (inline) await ctx.sessionRow('项目 B').locator('.thread-row').click()
            const dock = page.locator(inline ? '.reader-inline-interaction' : '.interaction-dock')
            const field = dock.getByPlaceholder('输入其他操作或答案')
            const preview = page
              .locator(inline ? '.reader-inline-interaction .request-card' : '.interaction-stack-preview')
              .filter({ hasText: '流中审批' })
            const old = page.locator('.interaction-stack-preview').filter({ hasText: '请保留这份草稿' })
            if (!inline) await button(dock, '输入').click()
            await field.fill('保留草稿')
            if (!inline) await button(dock, '收起交互面板').click()
            await page.waitForLoadState('networkidle')
            const entered = Promise.withResolvers()
            const delayDetails = Promise.withResolvers()
            const oldResponse = Promise.withResolvers()
            let phase = 'lag'
            const lagReads = []
            const detailReads = []
            const writes = []
            page.on('request', (r) => {
              if (r.method() === 'POST') writes.push(new URL(r.url()).pathname.split('/').at(-1))
            })
            await page.route('**/west/pending', async (route) => {
              if (phase !== 'lag') return route.fallback()
              const { epoch, revision } = versions.west
              lagReads.push(revision)
              versions.west.revision++
              publish()
              await delay(150)
              return route.fulfill({
                json: {
                  targetId: 'west',
                  epoch,
                  revision,
                  complete: true,
                  items: [
                    {
                      threadId: 'shared',
                      title: '项目 B',
                      attached: true,
                      pendingCount: 2,
                      pendingKeys: [known.key, added.key],
                      pendingUncertain: false,
                      blockingAttention: true,
                    },
                  ],
                },
              })
            })
            await page.route('**' + path, async (route) => {
              detailReads.push(phase)
              if (phase !== 'lag') return route.fallback()
              entered.resolve()
              if (outcome === 'withdrawn') await delayDetails.promise
              try {
                return await route.fulfill({
                  json: {
                    targetId: 'west',
                    threadId: 'shared',
                    epoch: versions.west.epoch,
                    attached: true,
                    needsAttention: true,
                    pendingUncertain: false,
                    pending: [known, added],
                  },
                })
              } finally {
                oldResponse.resolve()
              }
            })
            try {
              const hinted = Promise.race([
                entered.promise,
                delay(6500, null, { ref: false }).then(() => {
                  throw Error('expected a gated H091')
                }),
              ])
              const at = performance.now()
              versions.west.revision++
              publish()
              await hinted
              const ms = Math.round(performance.now() - at)
              assert.ok(lagReads.length > 0)
              assert.equal(detailReads[0], 'lag')
              if (outcome === 'confirmed') {
                await preview.waitFor()
                if (!inline) await preview.click()
                const accept = button(dock, inline ? '允许本次' : '同意本次')
                await accept.waitFor()
                assert.ok(await accept.isDisabled())
                assert.ok(await button(dock, '拒绝').isDisabled())
                await accept.evaluate((el) => el.click())
                assert.deepEqual(writes, [])
                if (!inline) await old.click()
                controls.windowFixtures.west = [known, added]
              }
              phase = 'current'
              const refreshed =
                outcome === 'withdrawn'
                  ? page.waitForResponse(
                      async (r) =>
                        r.url().endsWith(path) &&
                        r.ok() &&
                        (await r.json()).pending.every((item) => item.key === known.key),
                    )
                  : null
              const index = page.waitForResponse(
                async (r) =>
                  r.url().endsWith('/west/pending') &&
                  r.ok() &&
                  (await r.json()).revision === versions.west.revision,
              )
              versions.west.revision++
              publish()
              const authoritative = await (await index).json()
              assert.deepEqual(
                authoritative.items[0].pendingKeys,
                outcome === 'confirmed' ? [known.key, added.key] : [known.key],
              )
              if (outcome === 'withdrawn') {
                await page.evaluate(() => {
                  window.newSiblingObserved = false
                  const observer = new MutationObserver(() => {
                    if (
                      Array.from(
                        document.querySelectorAll(
                          '.interaction-stack-preview,.reader-inline-interaction .request-card',
                        ),
                      ).some((node) => node.textContent.includes('流中审批'))
                    )
                      window.newSiblingObserved = true
                  })
                  observer.observe(document.body, { subtree: true, childList: true, characterData: true })
                })
                await refreshed
                delayDetails.resolve()
                await oldResponse.promise
                await page.evaluate(
                  () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
                )
              } else {
                if (!inline) await preview.click()
                await button(dock, inline ? '允许本次' : '同意本次')
                  .and(page.locator(':enabled'))
                  .waitFor()
                if (!inline) await old.click()
              }
              if (!inline) await button(dock, '输入').click()
              assert.equal(await field.inputValue(), '保留草稿')
              assert.deepEqual(writes, [])
              assert.deepEqual(ctx.windowWrites, [])
              const reappeared =
                outcome === 'withdrawn' && (await page.evaluate(() => window.newSiblingObserved))
              t.diagnostic(
                JSON.stringify({
                  outcome,
                  inline,
                  ms,
                  reappeared,
                  lagReads: lagReads.length,
                  detailReads,
                  writes: writes.length,
                }),
              )
              assert.equal(
                reappeared,
                false,
                'A late detail showed the provisional approval after the current index had removed its hint',
              )
            } finally {
              delayDetails.resolve()
            }
          },
          inline ? { personal: { revision: 1, settings: { autoInteractionPopup: false } } } : {},
        ),
    )
  }

test('F15-005 W18-629/821 one confirmed inline answer cannot hide a later approval during a stream', async () => {
  let lag = false
  let workspace
  let lagReads = 0
  await withWorkspaceFixture(
    async (ctx) => {
      const { page, controls, versions, publish } = ctx
      workspace = ctx
      const first = {
        ...known,
        questions: [
          { id: 'q', header: '选择', question: '原问题', options: [{ label: '甲' }, { label: '乙' }] },
        ],
      }
      controls.windowFixtures = { east: [], west: [first] }
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 B').locator('.thread-row').click()
      const inline = page.locator('.reader-inline-interaction')
      const before = inline.getByText('原问题', { exact: true })
      const accept = button(inline, '允许本次')
      await before.waitFor()
      const writes = []
      const post = '**' + path + '/' + first.key + '/responses'
      await page.route(post, async (route) => {
        const { operationId, answers } = route.request().postDataJSON()
        writes.push(answers)
        await route.fulfill({
          json: {
            targetId: 'west',
            threadId: 'shared',
            operationId,
            action: 'interaction',
            state: 'confirmed',
            reviewed: false,
          },
        })
      })
      await Promise.all([page.waitForResponse(post), button(inline, '甲').click()])
      await before.waitFor({ state: 'detached' })
      await page.waitForLoadState('networkidle')
      assert.deepEqual(writes, [{ q: ['甲'] }])
      lag = true
      const next = page.waitForResponse(
        async (r) => r.url().endsWith(path) && r.ok() && (await r.json()).pending[0]?.key === added.key,
      )
      controls.windowFixtures.west = [added]
      versions.west.revision++
      publish()
      await next
      await accept.waitFor({ timeout: 2500 })
      assert.ok(lagReads > 0)
      assert.ok(await accept.isDisabled())
      assert.ok(await button(inline, '拒绝').isDisabled())
      assert.equal(await before.count(), 0)
      lag = false
      const current = page.waitForResponse(
        async (r) =>
          r.url().endsWith('/west/pending') && r.ok() && (await r.json()).revision === versions.west.revision,
      )
      versions.west.revision++
      publish()
      await current
      await accept.and(page.locator(':enabled')).waitFor()
      assert.deepEqual(writes, [{ q: ['甲'] }])
      assert.deepEqual(ctx.windowWrites, [])
    },
    {
      personal: { revision: 1, settings: { autoInteractionPopup: false } },
      async beforePendingResponse(index) {
        if (!lag || index.targetId !== 'west') return
        lagReads++
        workspace.versions.west.revision++
        workspace.publish()
        await delay(180)
      },
    },
  )
})

for (const inline of [true, false]) {
  test(
    'W18-643/644/660/821 replacing one unconfirmed preview withdraws its cards before new details · ' +
      (inline ? 'inline' : 'dock'),
    async () => {
      let workspace
      let lag = false
      await withWorkspaceFixture(
        async (ctx) => {
          workspace = ctx
          const { page, controls, versions, publish } = ctx
          page.setDefaultTimeout(8000)
          ctx.updateAttention(false, undefined, false)
          controls.windowFixtures = { east: [], west: [] }
          await loginWorkspace(ctx)
          if (inline) await ctx.sessionRow('项目 B').locator('.thread-row').click()
          await page.waitForLoadState('networkidle')
          const panel = page.locator(inline ? '.reader-inline-interaction' : '.interaction-dock')
          const deny = button(panel, '拒绝')
          const label = (title) =>
            inline
              ? panel.getByText(title, { exact: true })
              : panel.locator('.interaction-banner-main[aria-label*="' + title + '"]')
          const change = (request) => {
            controls.windowFixtures.west = [request]
            versions.west.revision++
            publish()
          }
          const following = {
            ...added,
            key: 'replacement',
            title: '后续审批',
            contextVersion: 'd'.repeat(64),
          }
          const release = Promise.withResolvers()
          const writes = []
          page.on('request', (r) => {
            if (r.method() === 'POST') writes.push(r.method())
          })
          lag = true
          change(added)
          await label(added.title).waitFor()
          assert.ok(await deny.isDisabled())
          await page.route('**' + path, async (route) => {
            await release.promise
            await route.fallback()
          })
          try {
            const sent = page.waitForRequest('**' + path)
            change(following)
            await sent
            await label(added.title).waitFor({ state: 'detached', timeout: 1800 })
            assert.equal(await label(following.title).count(), 0)
            assert.equal(await ctx.sessionRow('项目 B').locator('.red-dot.big').count(), 0)
            assert.deepEqual(writes, [])
          } finally {
            release.resolve()
          }
          await label(following.title).waitFor()
          assert.ok(await deny.isDisabled())
          change({ ...added, title: '重现审批', contextVersion: 'f'.repeat(64) })
          await label('重现审批').waitFor()
          assert.ok(await deny.isDisabled())
          assert.equal(await label(added.title).count(), 0)
          assert.equal(await label(following.title).count(), 0)
          lag = false
          versions.west.revision++
          publish()
          await deny.and(page.locator(':enabled')).waitFor()
          assert.deepEqual(writes, [])
          assert.deepEqual(ctx.windowWrites, [])
        },
        {
          ...(inline ? { personal: { revision: 1, settings: { autoInteractionPopup: false } } } : {}),
          async beforePendingResponse(index) {
            if (!lag || index.targetId !== 'west') return
            workspace.versions.west.revision++
            workspace.publish()
            await delay(180)
          },
        },
      )
    },
  )
}

for (const inline of [true, false]) {
  test(
    'INT-069 a preview stays read-only after manual verification · ' + (inline ? 'inline' : 'dock'),
    async () => {
      let workspace
      let lag = false
      await withWorkspaceFixture(
        async (ctx) => {
          workspace = ctx
          const { page, controls, versions, publish } = ctx
          page.setDefaultTimeout(8000)
          ctx.updateAttention(false, undefined, false)
          controls.windowFixtures = { east: [], west: [] }
          await loginWorkspace(ctx)
          if (inline) await ctx.sessionRow('项目 B').locator('.thread-row').click()
          await page.waitForLoadState('networkidle')
          const panel = page.locator(inline ? '.reader-inline-interaction' : '.interaction-dock')
          const deny = button(panel, '拒绝')
          lag = true
          controls.windowFixtures.west = [added]
          versions.west.revision++
          publish()
          await deny.waitFor()
          assert.ok(await deny.isDisabled())
          await page.route('**' + path, (r) =>
            r.fulfill({ status: 503, json: { code: 'TARGET_READ_UNAVAILABLE' } }),
          )
          versions.west.revision++
          publish()
          await panel
            .getByRole('alert')
            .filter({ hasText: /暂时无法作答/ })
            .waitFor()
          assert.equal(await deny.count(), 0)
          if (!inline) await panel.locator('.interaction-banner-main').click()
          const retry = button(panel, '重新核验')
          await retry.waitFor()
          assert.ok(await retry.isEnabled())
          await page.unroute('**' + path)
          await retry.click()
          await deny.waitFor()
          assert.ok(await deny.isDisabled())
          assert.deepEqual(ctx.interactionWrites, [])
          assert.deepEqual(ctx.windowWrites, [])
          lag = false
        },
        {
          ...(inline ? { personal: { revision: 1, settings: { autoInteractionPopup: false } } } : {}),
          async beforePendingResponse(index) {
            if (!lag || index.targetId !== 'west') return
            workspace.versions.west.revision++
            workspace.publish()
            await delay(180)
          },
        },
      )
    },
  )
}
