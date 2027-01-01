import { assert, button, field, fixtureDeployment, test } from './harness.mjs'
import { workbench, phone, tick, gone } from './workbench.mjs'

const wide = { width: 1200, height: 800 }

async function prepare({ page: p, open, chat, input }) {
  await open()
  await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
  await button(p, '返回会话列表').tap()
  await gone(chat)
  await p.setViewportSize(wide)
  await input.waitFor()
  await p.locator('.attach-button:enabled').waitFor()
}

async function showList(p) {
  await p.setViewportSize(phone.viewport)
  await gone(p.locator('main.chat'))
  await tick(p)
}

test('failed delivery confirmation stays open on a narrow list, but a hidden chat cannot retry', () =>
  workbench(async (ctx) => {
    const { page: p, input, controls, commandWrites } = ctx
    await prepare(ctx)
    controls.rejectNext = true
    await input.fill('待核对原稿')
    await p.locator('button.send:enabled').click()
    await button(p, '发送失败').waitFor()
    await input.fill('其他草稿')
    await p.locator('button.send:enabled').waitFor()
    await button(p, '发送失败').click()
    const box = p.getByRole('dialog', { name: '重新发送消息？' })
    await box.waitFor()
    await showList(p)
    // CHECK probes-mid-retry-hidden
    assert.ok(await box.isVisible())
    await button(box, '重新发送').tap()
    await gone(box)
    const note = p.getByText('当前会话暂时无法发送，请稍后重试。')
    await note.waitFor({ state: 'attached' })
    assert.equal(await note.isVisible(), false)
    await p.setViewportSize(wide)
    await note.waitFor()
    assert.equal(await input.inputValue(), '其他草稿')
    assert.equal(commandWrites.length, 1)
    assert.ok(await button(p, '发送失败').isVisible())
  }, phone))

test('interrupt confirmation retires without a write when a desktop pane becomes a narrow list', () =>
  workbench(
    async (ctx) => {
      const { page: p, commandWrites } = ctx
      await prepare(ctx)
      await p.locator('.composer-stop:enabled').click()
      const box = p.getByRole('dialog', { name: '停止当前任务？' })
      await box.waitFor()
      await showList(p)
      // CHECK probes-mid-interrupt-hidden
      assert.equal(await box.count(), 0)
      await p.setViewportSize(wide)
      await p.locator('.composer-stop:enabled').waitFor()
      assert.equal(await box.count(), 0)
      assert.equal(commandWrites.length, 0)
    },
    phone,
    ({ a }) => Object.assign(a, { status: 'active', activeTurnId: 'active-fixture' }),
  ))

test('overflow transfer remains available for an unchanged session and directory behind the narrow list', () =>
  workbench(
    async (ctx) => {
      const { page: p, commandWrites } = ctx
      await prepare(ctx)
      const posts = []
      await p.route('**/project-files?*', (route) => {
        const request = route.request()
        posts.push([new URL(request.url()).pathname, request.method(), request.headers()['x-rc-file-name']])
        return route.fulfill({ status: 201, json: { name: 'fixture.txt', size: 9 } })
      })
      const [picker] = await Promise.all([p.waitForEvent('filechooser'), button(p, '添加附件').click()])
      await picker.setFiles({ name: 'fixture.txt', mimeType: 'text/plain', buffer: Buffer.alloc(9, 97) })
      const offer = p.getByRole('dialog', { name: '附件超限' })
      await offer.waitFor()
      const cwd = await offer.locator('code').innerText()
      await showList(p)
      // CHECK probes-mid-overflow-hidden
      assert.equal(await offer.locator('code').innerText(), cwd)
      assert.ok(cwd.length > 0)
      assert.equal(posts.length, 0)
      await button(offer, '上传原文件').tap()
      await gone(offer)
      const note = p.getByText('已上传到工程目录 · fixture.txt')
      await note.waitFor({ state: 'attached' })
      assert.equal(await note.isVisible(), false)
      await p.setViewportSize(wide)
      await note.waitFor()
      assert.deepEqual(posts, [['/api/v2/targets/east/threads/shared/project-files', 'POST', 'fixture.txt']])
      assert.equal(commandWrites.length, 0)
    },
    {
      ...phone,
      deployment: () => fixtureDeployment({ messageLimits: { textFileBytes: 5, projectFileBytes: 24 } }),
    },
  ))

test('history search locates the old match without opening a hidden pane on a narrow list', () =>
  workbench(async (ctx) => {
    const { page: p, chat, commandWrites } = ctx
    await prepare(ctx)
    await p.route('**/targets/east/threads/shared/history-search', (route) =>
      route.fulfill({
        json: {
          matches: [{ turnId: 'turn', itemId: 'input', role: 'user', excerpt: '历史输入 A' }],
          scanned: 1,
          partialCount: 0,
          limitReached: false,
          nextCursor: null,
        },
      }),
    )
    await button(p, '当前会话更多操作').click()
    await button(p, '展开全部操作').click()
    await button(p.getByRole('dialog', { name: '会话管理' }), '查找消息').click()
    await field(p, '查找已加载消息').fill('最近消息')
    await button(p, '搜索更早历史').click()
    const panel = p.getByRole('dialog', { name: '搜索会话历史' })
    await field(panel, '历史搜索词').fill('历史输入')
    await button(panel, '开始搜索').click()
    const locate = button(panel, '定位已加载消息')
    await locate.waitFor()
    await showList(p)
    // CHECK probes-mid-history-hidden
    assert.ok(await panel.isVisible())
    await locate.tap()
    await gone(panel)
    assert.equal(await chat.isVisible(), false)
    await p.setViewportSize(wide)
    await chat.waitFor()
    assert.equal(await field(p, '查找已加载消息').inputValue(), '历史输入')
    assert.match(await chat.locator('.message-match').innerText(), /历史输入 A/)
    assert.equal(commandWrites.length, 0)
  }, phone))
