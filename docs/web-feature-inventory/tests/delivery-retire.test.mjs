import { assert, button, test } from './harness.mjs'
import { gone, workbench } from './workbench.mjs'

const text = '待移除的模拟消息'
async function reject({ page: p, open, controls, input }) {
  await open()
  controls.rejectNext = true
  await input.fill(text)
  await p.locator('button.send:enabled').click()
  await button(p, '发送失败').waitFor()
  await p.locator('.attach-button:enabled').waitFor()
  assert.equal(await input.inputValue(), '')
  await input.blur()
}

test('a confirmed synthetic delete retires the old preview, even if the fixture republishes that ID', () =>
  workbench(async (ctx) => {
    const { page: p, open, sessionRow, commandWrites } = ctx
    await reject(ctx)
    let deleted
    // A synthetic receipt only. The fixture keeps the row, enabling a second selection of the same ID.
    await p.route('**/targets/east/threads/shared', async (route) => {
      if (route.request().method() !== 'DELETE') return route.fallback()
      deleted = route.request().postDataJSON()
      await route.fulfill({
        json: {
          accepted: true,
          targetId: 'east',
          threadId: 'shared',
          operationId: deleted.operationId,
          action: 'delete',
          state: 'confirmed',
          reviewed: false,
        },
      })
    })
    const entry = sessionRow('项目 A')
    await entry.locator('.row-more').click()
    await button(entry, '删除').click()
    const d = p.getByRole('dialog', { name: '永久删除会话' })
    await button(d, '确认删除').click()
    await gone(d)
    assert.equal(deleted.confirmId, 'shared')
    await open()
    await p.locator('.attach-button:enabled').waitFor()
    // CHECK delivery-delete
    assert.equal(await p.getByText(text, { exact: true }).count(), 0)
    assert.equal(await button(p, '发送失败').count(), 0)
    assert.equal(commandWrites.length, 1)
  }))

for (const code of [401, 403]) {
  test('unavailable history scope removes rejected actions after ' + code, () =>
    workbench(async (ctx) => {
      const { page: p, open, sessionRow, controls, commandWrites } = ctx
      await reject(ctx)
      await open('项目 B')
      await p.getByText('项目 B 最近消息', { exact: true }).waitFor()
      const path = '/api/v2/targets/east/threads/shared/transcript'
      if (code === 401) controls.expireOnRead = path
      else
        await p.route(
          '**' + path + '*',
          (route) => route.fulfill({ status: 403, json: { detail: 'Fixture unavailable' } }),
          { times: 1 },
        )
      const response = p.waitForResponse((r) => new URL(r.url()).pathname === path && r.status() === code)
      await sessionRow('项目 A').locator('.thread-row').click()
      await response
      if (code === 401) {
        // CHECK delivery-expire
        await button(p, '登录').waitFor()
      } else {
        await p.getByText('你的远程工作台', { exact: true }).waitFor()
        await open()
        await p.locator('.attach-button:enabled').waitFor()
      }
      // CHECK delivery-forbidden
      assert.equal(await p.getByText(text, { exact: true }).count(), 0)
      assert.equal(await button(p, '发送失败').count(), 0)
      assert.equal(commandWrites.length, 1)
    }),
  )
}

test('a rejected bubble alone delays asset replacement until device data is cleared', () =>
  workbench(async (ctx) => {
    const { page: p, controls, commandWrites } = ctx
    p.setDefaultTimeout(12000)
    await reject(ctx)
    const frame = p.mainFrame()
    let loads = 0
    p.on('request', (req) => {
      if (req.isNavigationRequest() && req.frame() === frame) loads++
    })
    const index = new URL(p.url()).origin + '/'
    await p.route(index, async (route) => {
      if (route.request().resourceType() !== 'fetch') return route.continue()
      const response = await route.fetch()
      const html = await response.text()
      await route.fulfill({ response, body: html.replace('/assets/index-', '/assets/index-next-') })
    })
    const build = p.waitForResponse((r) => r.url() === index && r.request().resourceType() === 'fetch')
    controls.eventSocket.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
    await build
    await gone(p.locator('.service-notice'))
    await p.locator('.attach-button:enabled').waitFor()
    await p.evaluate(() => new Promise((resolve) => setTimeout(resolve, 2750)))
    // CHECK delivery-assets
    assert.equal(loads, 0)
    assert.equal(await button(p, '发送失败').count(), 1)
    await button(p, /用户账户菜单$/).click()
    await p.getByRole('menuitem', { name: '用户资料' }).click()
    const profile = p.getByRole('dialog', { name: '用户资料' })
    p.once('dialog', (d) => d.accept())
    await button(profile, '清除本设备界面数据').click()
    await profile.getByRole('status').waitFor()
    await button(profile, '关闭用户资料').click()
    await p.waitForEvent('load')
    assert.equal(loads, 1)
    assert.equal(commandWrites.length, 1)
  }))
