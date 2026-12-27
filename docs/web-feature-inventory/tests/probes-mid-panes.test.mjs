import { assert, button, field, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

async function widen(p) {
  await p.setViewportSize({ width: 1230, height: 810 })
  await p.locator('.workspace:not(.mobile-layout)').waitFor()
  await tick(p)
}
async function narrow(p) {
  await p.setViewportSize(phone.viewport)
  await p.locator('.workspace.mobile-layout').waitFor()
  await tick(p)
}

async function showSearch(p) {
  await button(p, '当前会话更多操作').click()
  if (!(await p.locator('.workspace.mobile-layout').count())) await button(p, '展开全部操作').click()
  await button(p.getByRole('dialog', { name: '会话管理' }), '查找消息').click()
  const query = field(p, '查找已加载消息')
  await query.fill('项目')
  await button(p, '下一个匹配').waitFor()
  return query
}

test('mobile back and a wider second pane keep the hidden editor and local query, not a bookmark', () =>
  workbench(async ({ page: p, input, chat, open, commandWrites }) => {
    await open()
    await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await input.fill('双栏草稿')
    const query = await showSearch(p)
    await query.blur()
    await p.evaluate(() => {
      window.firstInput = document.querySelector('.composer-editor textarea')
      window.firstQuery = document.querySelector('.message-search input')
    })
    await button(p, '返回会话列表').tap()
    await gone(chat)
    // CHECK probes-mid-back-keeps-controls
    assert.deepEqual(
      await p.evaluate(() => [
        firstInput.isConnected,
        firstQuery.isConnected,
        firstInput.value,
        firstQuery.value,
        !!history.state?.codexRcOpenSession,
      ]),
      [true, true, '双栏草稿', '项目', false],
    )
    await widen(p)
    await query.waitFor()
    // CHECK probes-mid-widen-after-back
    assert.ok(await input.isVisible())
    assert.ok(await button(p, '下一个匹配').isEnabled())
    assert.equal(await input.inputValue(), '双栏草稿')
    assert.equal(await query.inputValue(), '项目')
    assert.equal(await p.evaluate(() => !!history.state?.codexRcOpenSession), false)
    await narrow(p)
    await gone(chat)
    assert.ok(await p.locator('.sessions').isVisible())
    await widen(p)
    await p.reload()
    await p.getByText('你的远程工作台', { exact: true }).waitFor()
    assert.equal(await query.count(), 0)
    assert.equal(commandWrites.length, 0)
  }, phone))

for (const collapse of [true, false]) {
  test(`full screen width crossover keeps desktop editor preference ${collapse}`, () =>
    workbench(
      async ({ page: p, open, input, chat, commandWrites }) => {
        await open()
        await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
        await input.fill('阅读后仍在')
        const query = await showSearch(p)
        await query.blur()
        await button(p, '窗口内全屏').click()
        if (collapse) await button(p, '收起输入区').click()
        await narrow(p)
        // CHECK probes-mid-fullscreen-narrow
        assert.ok(await p.locator('.workspace.mobile-layout.chat-reading.chat-fullscreen').isVisible())
        assert.equal(await p.locator('.chat-header').isVisible(), false)
        assert.equal(await input.isVisible(), false)
        assert.ok(await query.isVisible())
        assert.equal(await query.inputValue(), '项目')
        await widen(p)
        // CHECK probes-mid-fullscreen-wide
        assert.equal(await input.isVisible(), !collapse)
        assert.ok(await button(p, collapse ? '展开输入区' : '收起输入区').isVisible())
        if (collapse) await button(p, '展开输入区').click()
        assert.equal(await input.inputValue(), '阅读后仍在')
        assert.equal(await query.inputValue(), '项目')
        assert.equal(commandWrites.length, 0)
      },
      { hasTouch: true, viewport: { width: 1230, height: 810 } },
    ))
}

test('in mobile reading mode local search stays usable and editor Escape obeys search precedence', () =>
  workbench(async ({ page: p, open, input, chat, commandWrites }) => {
    await open()
    await chat.getByText('项目 A 最近消息', { exact: true }).waitFor()
    await input.fill('查找不提交草稿')
    const query = await showSearch(p)
    await query.blur()
    await chat.tap({ position: { x: 3, y: 30 } })
    await gone(input)
    // CHECK probes-mid-fullscreen-search
    assert.ok(await query.isVisible())
    await query.fill('最近消息')
    await query.press('Enter')
    assert.ok(await button(p, '下一个匹配').isEnabled())
    await query.press('Escape')
    await gone(query)
    // CHECK probes-mid-fullscreen-escape
    assert.ok(await p.locator('.workspace.chat-reading').isVisible())
    assert.equal(await p.locator('.chat-header').isVisible(), false)
    await p.keyboard.press('Escape')
    await input.waitFor()
    assert.equal(await input.inputValue(), '查找不提交草稿')
    assert.equal(commandWrites.length, 0)
  }, phone))
