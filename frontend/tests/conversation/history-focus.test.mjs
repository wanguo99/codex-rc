import { strict as assert } from 'node:assert'
import test from 'node:test'
import { openSessionActions } from '../session-inspection.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const inDialog = (dialog) => dialog.evaluate((element) => element.contains(document.activeElement))

for (const hasTouch of [false, true]) {
  test(
    'W12-028/032/038 · search and close preview keep Esc usable · ' + (hasTouch ? 'touch' : 'desktop'),
    () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, sessionRow } = ctx
          ctx.updateAttention(false, undefined, false)
          await loginWorkspace(ctx)
          const activate = (element) => (hasTouch ? element.tap() : element.click())
          const text = '合成历史回复'
          const path = '**/targets/east/threads/shared/'
          const gate = Promise.withResolvers()
          let queries = 0
          await page.route(path + 'history-search', async (r) => {
            queries++
            if (queries === 1) {
              await gate.promise
              return r.fulfill({ headers: { 'X-RC-Stub': 'true' }, json: { matches: [] } })
            }
            return r.fulfill({
              json: {
                scanned: 1,
                limitReached: false,
                partialCount: 0,
                nextCursor: null,
                matches: [{ turnId: 'one', itemId: 'reply', role: 'assistant', excerpt: text }],
              },
            })
          })
          await page.route(path + 'items/reply?*', (r) => r.fulfill({ json: { text, nextOffset: null } }))
          await activate(sessionRow('项目 A').locator('.thread-row'))
          await activate(button(await openSessionActions(page), '查找消息'))
          await page.getByLabel('查找已加载消息', { exact: true }).fill('合成')
          const open = button(page, '搜索更早历史')
          await activate(open)
          const dialog = page.getByRole('dialog', { name: '搜索会话历史', exact: true })
          const start = button(dialog, '开始搜索')
          const query = dialog.getByLabel('历史搜索词')
          await query.fill('合成')
          await start.focus()
          await activate(start)
          try {
            await button(dialog, '停止').waitFor()
            assert.ok(await inDialog(dialog))
            await query.focus()
          } finally {
            gate.resolve()
          }
          await dialog.getByText('当前服务暂不支持此操作。', { exact: true }).waitFor()
          assert.equal(await query.inputValue(), '合成')
          assert.ok(await query.evaluate((el) => document.activeElement === el))
          await activate(start)
          const read = button(dialog, '查看原消息')
          await read.waitFor()
          assert.ok(await inDialog(dialog))
          await activate(read)
          const preview = dialog.locator('.history-search-preview')
          await preview.getByText(text, { exact: true }).waitFor()
          const close = button(preview, '关闭')
          await close.focus()
          await activate(close)
          await preview.waitFor({ state: 'detached' })
          assert.ok(await inDialog(dialog))
          await page.keyboard.press('Escape')
          await dialog.waitFor({ state: 'detached' })
          assert.equal(queries, 2)
          assert.ok(await open.evaluate((el) => document.activeElement === el))
        },
        { hasTouch, viewport: hasTouch ? { width: 390, height: 844 } : undefined },
      ),
  )
}
