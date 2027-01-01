import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

for (const choice of ['select', 'return', 'inline', 'before-mount', 'restore', 'list', 'device']) {
  const mobile = choice === 'return'
  const inline = choice === 'inline'
  const startup = choice === 'before-mount' || choice === 'restore'
  test(
    'FE13.12: an explicit choice supersedes a pending ticket but automatic restoration does not · ' + choice,
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, sessionRow, controls } = ctx
          page.setDefaultTimeout(8000)
          ctx.updateAttention(inline, undefined, false)
          await loginWorkspace(ctx)
          await sessionRow('项目 A').locator('.thread-row').click()
          await controls.waitForLiveSelection('east', 'shared')
          const editor = page.getByLabel('会话消息输入', { exact: true })
          await editor.waitFor()
          await page.waitForFunction(() => history.state?.codexRcOpenSession?.account)
          const destination = inline
            ? { target: 'east', thread: 'auxiliary-id' }
            : { target: 'west', thread: 'shared' }
          const ticket = 't'.repeat(32)
          const url = '**/notifications/open/' + ticket
          const release = Promise.withResolvers()
          await page.route(url, async (route) => {
            await release.promise
            return route.fulfill({ json: destination })
          })
          let lookup, selected
          try {
            const requested = page.waitForRequest(url)
            if (startup) {
              // Start the ticket before there is a mounted workspace. The stored
              // location should restore on its own, without retiring the new ticket.
              const asset = Promise.withResolvers()
              const path = '**/assets/SessionWorkspace-*.js'
              await page.route(path, async (route) => {
                await asset.promise
                return route.continue()
              })
              try {
                const loading = page.waitForRequest(path)
                await page.evaluate(
                  (ticket) => history.replaceState(history.state, '', '/?initial=1#notice=' + ticket),
                  ticket,
                )
                await page.reload({ waitUntil: 'commit' })
                lookup = (await Promise.all([requested, loading]))[0]
              } finally {
                asset.resolve()
              }
              await page.locator('.chat-heading h2').filter({ hasText: '项目 A' }).waitFor()
              await controls.waitForLiveSelection('east', 'shared')
            } else {
              await page.evaluate(
                (ticket) =>
                  navigator.serviceWorker.dispatchEvent(
                    new MessageEvent('message', { data: { type: 'rc-open-notice', ticket } }),
                  ),
                ticket,
              )
              lookup = await requested
            }
            if (mobile) {
              await page.getByRole('button', { name: '返回会话列表', exact: true }).tap()
              await controls.waitForLiveSelection(undefined, undefined)
            } else if (inline) {
              await page.getByRole('button', { name: '快捷处理 项目 B', exact: true }).click()
              await controls.waitForLiveSelection('west', 'shared')
            } else if (choice === 'list' || choice === 'device') {
              await editor.fill('保留当前草稿')
              if (choice === 'list') {
                await ctx.statusFilter.selectOption('loaded')
                await page.getByRole('button', { name: '会话列表', exact: true }).click()
              } else {
                await page.getByRole('button', { name: '连接管理', exact: true }).click()
                const panel = page.getByRole('dialog', { name: '连接管理', exact: true })
                await panel
                  .locator('[data-environment-id="east"]')
                  .getByRole('button', { name: '查看会话', exact: true })
                  .click()
                await panel.waitFor({ state: 'detached' })
              }
              assert.equal(await page.getByLabel('筛选类型', { exact: true }).inputValue(), 'device')
            } else if (choice !== 'restore') {
              await sessionRow('辅助项目').locator('.thread-row').click()
              await controls.waitForLiveSelection('east', 'auxiliary-id')
              await editor.fill('手动选择后的草稿')
            }
            selected = controls.liveSelection
          } finally {
            release.resolve()
          }
          const reply = await lookup.response()
          if (choice === 'restore') {
            assert.equal(reply?.status(), 200)
            await controls.waitForLiveSelection('west', 'shared')
            assert.equal(await page.locator('.chat-heading h2').textContent(), '项目 B')
          } else {
            if (reply?.ok()) {
              await reply.finished()
              await page.evaluate(
                () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
              )
            }
            assert.equal(controls.liveSelection, selected)
            assert.equal(
              ctx.reads.some((path) =>
                path.includes('/' + destination.target + '/threads/' + destination.thread + '/transcript'),
              ),
              false,
            )
            if (mobile) {
              assert.equal(await page.locator('.workspace.mobile-chat').count(), 0)
              assert.equal(await page.evaluate(() => history.state?.codexRcOpenSession ?? null), null)
            } else if (inline) {
              assert.equal(await page.locator('.chat-heading h2').textContent(), '项目 B')
              await page.getByRole('group', { name: '待处理交互', exact: true }).waitFor()
            } else if (choice === 'list' || choice === 'device') {
              assert.equal(await page.locator('.chat-heading h2').textContent(), '项目 A')
              assert.equal(await ctx.deviceFilter.inputValue(), choice === 'list' ? '' : 'east')
              assert.equal(await editor.inputValue(), '保留当前草稿')
            } else {
              assert.equal(await page.locator('.chat-heading h2').textContent(), '辅助项目')
              assert.equal(await editor.inputValue(), '手动选择后的草稿')
            }
            assert.equal(reply?.status() ?? null, null)
          }
          assert.deepEqual(ctx.commandWrites, [])
          assert.deepEqual(ctx.interactionWrites, [])
          assert.deepEqual(ctx.lifecycleWrites, [])
        },
        mobile
          ? { viewport: { width: 390, height: 844 }, hasTouch: true }
          : inline
            ? { personal: { revision: 1, settings: { autoInteractionPopup: false } } }
            : {},
      ),
  )
}
