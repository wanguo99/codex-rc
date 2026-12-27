import { assert, button, focused, test } from './harness.mjs'
import { tick, workbench } from './workbench.mjs'

test('desktop keyboard toggles the inline actions and guards both valid moves while expanded', () =>
  workbench(
    async ({ page, sessionRow, preferenceWrites, sessionOrderWrites }) => {
      const entry = sessionRow('项目 A')
      const row = entry.locator('.thread-row')
      const more = button(entry, '快捷操作 east · 项目 A')
      const actions = entry.getByRole('group', { name: '会话快捷功能' })
      const sort = page.getByLabel('会话排序')
      const titles = page.locator('.thread-row.row-reorderable .session-title-text')
      await titles.nth(2).waitFor()
      const order = ['项目 B', '项目 A', '辅助项目']
      assert.deepEqual(await titles.allTextContents(), order)
      const initialSort = await sort.inputValue()
      const changed = []
      page.on('request', (req) => {
        if (['PATCH', 'PUT'].includes(req.method())) changed.push(new URL(req.url()).pathname)
      })
      const state = async () => [
        await more.getAttribute('aria-expanded'),
        await actions.count(),
        await row.getAttribute('aria-current'),
        preferenceWrites.length,
        sessionOrderWrites.length,
        [...changed],
      ]
      const toggle = async (key) => {
        await more.press(key)
        await tick(page)
        const group = (await actions.count()) ? await actions.getAttribute('id') : null
        assert.equal(await more.getAttribute('aria-controls'), group)
        assert.equal(await focused(more), true)
        return state()
      }
      const open = ['true', 1, null, 0, 0, []]
      const closed = ['false', 0, null, 0, 0, []]
      // CHECK refresh-inline-open-enter
      assert.deepEqual(await toggle('Enter'), open)
      const arrow = async (key) => {
        await row.press(key)
        await tick(page)
        return [await state(), await titles.allTextContents(), await sort.inputValue()]
      }
      // CHECK refresh-inline-guard-up
      assert.deepEqual(await arrow('ArrowUp'), [open, order, initialSort])
      // CHECK refresh-inline-guard-down
      assert.deepEqual(await arrow('ArrowDown'), [open, order, initialSort])
      // CHECK refresh-inline-close-enter
      assert.deepEqual(await toggle('Enter'), closed)
      // CHECK refresh-inline-open-space
      assert.deepEqual(await toggle('Space'), open)
      // CHECK refresh-inline-close-space
      assert.deepEqual(await toggle('Space'), closed)
    },
    { viewport: { width: 1280, height: 820 } },
    ({ b }) => {
      b.lastInputAt = 60
    },
  ))

test('desktop inline keyboard pin and mute save once for the chosen target and keep the chat closed', async () => {
  const personal = { revision: 1, settings: { mutedSessions: [] } }
  await workbench(
    async ({ page, sessionRow, preferenceWrites, preferences, sessionOrderWrites, versions }) => {
      const entry = sessionRow('项目 A')
      const other = sessionRow('项目 B')
      const more = entry.locator('.row-more')
      const actions = entry.getByRole('group', { name: '会话快捷功能' })
      const activate = async (key, label, method, path) => {
        await more.press(key)
        await actions.waitFor()
        const [response] = await Promise.all([
          page.waitForResponse((r) => new URL(r.url()).pathname === path && r.request().method() === method),
          button(actions, label).press(key),
        ])
        assert.equal(response.status(), 200)
        await actions.waitFor({ state: 'detached' })
        await tick(page)
        assert.equal(await more.getAttribute('aria-expanded'), 'false')
        assert.equal(await page.locator('.thread-row[aria-current]').count(), 0)
        assert.equal(sessionOrderWrites.length, 0)
        return response.request().postDataJSON()
      }
      await entry.locator('.row-reorderable').waitFor()
      const pin = async (key, label) => {
        const body = await activate(key, label, 'PATCH', '/api/v2/targets/east/preferences')
        await entry.getByTitle('已置顶').waitFor({ state: label === '置顶' ? 'visible' : 'detached' })
        assert.equal(body.scope, preferences.east.scope)
        assert.equal(body.connectionEpoch, versions.east.epoch)
        assert.equal(await other.getByTitle('已置顶').count(), 0)
        assert.deepEqual(preferences.west.data.pins, [])
        assert.deepEqual(preferences.east.data, body.data)
        const title = await entry.locator('.thread-row').getAttribute('title')
        return [body.revision, preferenceWrites.length, body.data.pins, title]
      }
      // CHECK refresh-inline-pin-enter
      assert.deepEqual(await pin('Enter', '置顶'), [0, 1, ['shared'], '已置顶'])
      // CHECK refresh-inline-unpin-enter
      assert.deepEqual(await pin('Enter', '取消置顶'), [1, 2, [], null])
      // CHECK refresh-inline-pin-space
      assert.deepEqual(await pin('Space', '置顶'), [2, 3, ['shared'], '已置顶'])
      // CHECK refresh-inline-unpin-space
      assert.deepEqual(await pin('Space', '取消置顶'), [3, 4, [], null])
      const mute = async (key, label) => {
        const body = await activate(key, label, 'PUT', '/api/v2/appearance')
        const bell = entry.getByLabel('已勿扰')
        await bell.waitFor({ state: label === '勿扰' ? 'visible' : 'detached' })
        assert.equal(await other.getByLabel('已勿扰').count(), 0)
        assert.equal(await focused(more), true)
        assert.deepEqual(personal.settings.mutedSessions, body.settings.mutedSessions)
        assert.equal(preferenceWrites.length, 4)
        return [body.revision, personal.revision, body.settings.mutedSessions, await bell.count()]
      }
      const east = [{ target: 'east', threadId: 'shared' }]
      // CHECK refresh-inline-mute-enter
      assert.deepEqual(await mute('Enter', '勿扰'), [1, 2, east, 1])
      // CHECK refresh-inline-unmute-enter
      assert.deepEqual(await mute('Enter', '取消勿扰'), [2, 3, [], 0])
      // CHECK refresh-inline-mute-space
      assert.deepEqual(await mute('Space', '勿扰'), [3, 4, east, 1])
      // CHECK refresh-inline-unmute-space
      assert.deepEqual(await mute('Space', '取消勿扰'), [4, 5, [], 0])
    },
    { personal, viewport: { width: 1280, height: 820 } },
  )
})
