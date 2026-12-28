import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'
import { openSessionActions } from '../../frontend/tests/session-inspection.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const menu = '**/assets/SessionManagement-*.js'
const details = '**/assets/ThreadDetails-*.js'
const frames = (page) =>
  page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))

for (const mobile of [false, true]) {
  for (const fail of [true, false]) {
    test('W12-001/014/040/057–063/279 · inspection module · mobile=' + mobile + ' failure=' + fail, () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, sessionRow, commandWrites, interactionWrites } = ctx
          ctx.updateAttention(false, undefined, false)
          page.setDefaultTimeout(7000)
          const release = Promise.withResolvers()
          const open = (entry) => (mobile ? entry.tap() : entry.click())
          let menus = 0,
            loaded = 0,
            reads = 0
          await page.route(menu, (route) => {
            menus++
            return route.continue()
          })
          await page.route(details, async (route) => {
            loaded++
            await release.promise
            return fail ? route.abort() : route.continue()
          })
          // The shared fixture provides details only for the older west thread.
          await page.route('**/targets/east/threads/shared/details', (route) => {
            assert.equal(route.request().method(), 'GET')
            assert.equal(
              new URL(route.request().url()).pathname,
              '/api/v2/targets/east/threads/shared/details',
            )
            return route.fulfill({
              json: {
                targetId: 'east',
                epoch: ctx.versions.east.epoch,
                threadId: ctx.a.id,
                thread: ctx.a,
                children: { items: [], more: false },
                goal: { goal: { objective: '合成任务目标', status: 'active' } },
              },
            })
          })
          page.on('request', (r) => {
            if (new URL(r.url()).pathname.endsWith('/east/threads/shared/details')) reads++
          })
          await loginWorkspace(ctx)
          await open(sessionRow('项目 A').locator('.thread-row'))
          await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
          const editor = page.getByLabel('会话消息输入', { exact: true })
          await editor.fill('未发送的搜索草稿')
          const more = button(page, '当前会话更多操作')
          assert.deepEqual([menus, loaded, reads], [0, 0, 0])
          const [asset, actions] = await Promise.all([page.waitForResponse(menu), openSessionActions(page)])
          const body = await asset.text()
          assert.ok(asset.ok() && body.includes('查找已加载消息') && body.includes('导出当前已加载'))
          await open(button(actions, '查找消息'))
          const input = page.getByLabel('查找已加载消息', { exact: true })
          await input.and(page.locator(':focus')).waitFor()
          await input.fill('项目 A')
          await input.press('Escape')
          await more.and(page.locator(':focus')).waitFor()
          assert.deepEqual([menus, loaded, reads], [1, 0, 0])
          const trigger = button(await openSessionActions(page), '会话详情')
          const dialog = page.getByRole('dialog', { name: '会话详情', exact: true })
          const close = button(dialog, '关闭会话详情')
          const download = button(dialog, '导出已加载消息')
          try {
            await Promise.all([page.waitForRequest(details), open(trigger)])
            await close.and(page.locator(':focus')).waitFor()
            await dialog.getByText('正在加载会话详情…', { exact: true }).waitFor()
            await close.press('Shift+Tab')
            await download.and(page.locator(':focus')).waitFor()
            await download.press('Tab')
            await close.and(page.locator(':focus')).waitFor()
            assert.deepEqual([menus, loaded, reads], [1, 1, 0])
            if (!fail) {
              await close.press('Escape')
              await more.and(page.locator(':focus')).waitFor()
              const arrived = page.waitForResponse(details)
              release.resolve()
              assert.ok((await arrived).ok())
              await frames(page)
              assert.equal(await dialog.count(), 0)
              assert.equal(reads, 0)
              await open(button(await openSessionActions(page), '会话详情'))
              await dialog.getByText('合成任务目标', { exact: true }).waitFor()
            } else {
              release.resolve()
              await dialog
                .getByRole('alert')
                .filter({ hasText: '会话详情加载失败，请刷新页面后重试。' })
                .waitFor()
            }
            const downloads = []
            page.on('download', (f) => downloads.push(f))
            const exportFile = async (accept) => {
              let asked = false
              page.once('dialog', async (d) => {
                asked = d.type() === 'confirm' && d.message().includes('文件可能含敏感信息')
                if (accept) await d.accept()
                else await d.dismiss()
              })
              await open(download)
              assert.equal(asked, true)
            }
            await exportFile(false)
            await frames(page)
            assert.equal(downloads.length, 0)
            const [file] = await Promise.all([page.waitForEvent('download'), exportFile(true)])
            const data = JSON.parse(await readFile(await file.path(), 'utf8'))
            assert.equal(file.suggestedFilename(), 'codex-rc-shared.json')
            assert.equal(data.threadId, 'shared')
            assert.equal(data.scope, 'loaded-view')
            assert.equal(data.title, '项目 A')
            assert.match(JSON.stringify(data.turns), /项目 A 最近消息/)
            assert.doesNotMatch(JSON.stringify(data), /未发送的搜索草稿|项目 B/)
            await open(close)
            await more.and(page.locator(':focus')).waitFor()
            assert.equal(await editor.inputValue(), '未发送的搜索草稿')
            assert.deepEqual([downloads.length, menus, loaded, reads], [1, 1, 1, fail ? 0 : 1])
            assert.deepEqual([commandWrites, interactionWrites], [[], []])
          } finally {
            release.resolve()
          }
        },
        mobile ? { hasTouch: true, viewport: { width: 390, height: 820 } } : {},
      ),
    )
  }
}
