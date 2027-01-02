import { test, assert, button, component, mount } from './harness.mjs'
import { workbench, phone, tick } from './workbench.mjs'

const css = (el, property) => el.evaluate((node, key) => getComputedStyle(node)[key], property)
const size = (p, width, height = 900) => p.setViewportSize({ width, height })
const read = (page, selector, key) => css(page.locator(selector).first(), key)

test('侧栏工具按容器宽度独立换行，手机规则和缺少批量操作的分支单独判定', async (t) => {
  const p = await component(t)
  await p.evaluate(() => {
    document.querySelector('#app').innerHTML =
      '<div class="sessions"><div class="group-toolbar"><div class="list-actions"></div></div></div>'
  })
  const shape = async (width, variant = '', mobile = false) =>
    p.evaluate(
      ([width, variant, mobile]) => {
        const tools = document.querySelector('.group-toolbar')
        tools.style.cssText = 'width:' + width + 'px;box-sizing:content-box;flex:none'
        const actions = tools.firstElementChild
        actions.className = 'list-actions ' + variant
        tools.parentElement.classList.toggle('mobile-layout', mobile)
        return getComputedStyle(actions).gridTemplateAreas
      },
      [width, variant, mobile],
    )
  // CHECK width-small
  assert.deepEqual([await shape(210), await shape(211)], ['"batch quick" "view view"', '"batch view quick"'])
  // CHECK width-create
  assert.deepEqual(
    [await shape(244, 'has-create'), await shape(245, 'has-create')],
    ['"batch quick" "view view"', '"batch view quick"'],
  )
  // CHECK width-no-batch
  assert.equal(await shape(185, 'no-batch'), '"view quick"')
  // CHECK width-mobile
  assert.equal(await shape(195, 'has-create', true), '"batch quick" "view view"')
  // CHECK width-mobile-search
  assert.equal(await shape(280, 'has-create', true), '"batch view search"')
})

for (const touch of [true, false]) {
  test('审批候选、按键提示与行内审批高度 ' + (touch ? '触屏' : '鼠标'), async (t) => {
    const p = await component(t, { hasTouch: touch })
    await p.evaluate(() => {
      document.querySelector('#app').innerHTML =
        '<div class="chat"><div class="inline-interaction"><details class="request-approval-details" open></details></div><div class="composer-status"></div></div><div style="container-type:inline-size;width:480px" id="tester"><div class="request-approval"><div class="option-list"><button class="option"><span class="keycap">↵</span></button><small>提示</small></div></div></div><div class="interaction-dock"><label class="question"><input></label></div>'
    })
    const basis = () => read(p, '.option', 'flexBasis')
    // CHECK width-choice
    assert.match(await basis(), /50% - 3px/)
    await p.locator('#tester').evaluate((el) => (el.style.width = '481px'))
    assert.doesNotMatch(await basis(), /50%/)
    const hints = async () =>
      Promise.all(['.keycap', '.option-list > small'].map((sel) => read(p, sel, 'display')))
    await size(p, 1000, 541)
    // CHECK width-coarse
    assert.equal(
      (await hints()).every((k) => k === 'none'),
      touch,
    )
    if (touch) {
      // CHECK width-dock-touch
      assert.equal(await read(p, '.interaction-dock input', 'fontSize'), '16px')
    }
    await size(p, 1000, 540)
    // CHECK width-short
    assert.deepEqual(await hints(), ['none', 'none'])
    await size(p, 1000, 401)
    assert.notEqual(await read(p, '.composer-status', 'display'), 'none')
    await size(p, 1000, 400)
    // CHECK width-approval
    assert.equal(await read(p, '.composer-status', 'display'), 'none')
    await p.locator('details').evaluate((el) => (el.open = false))
    assert.notEqual(await read(p, '.composer-status', 'display'), 'none')
    await size(p, 760, 820)
    // CHECK width-dock-mobile
    assert.equal(await read(p, '.interaction-dock input', 'fontSize'), '16px')
  })
}
test('标题中等宽度隐藏实时标签，低高度时菜单和对话框变紧凑', () =>
  workbench(async ({ page: p, open }) => {
    await open()
    const live = p.locator('.chat-header .live-label')
    await size(p, 1101, 701)
    assert.ok(await live.isVisible())
    for (const width of [1100, 990, 761]) {
      await size(p, width, 701)
      await tick(p)
      // CHECK width-live
      assert.equal(await css(live, 'display'), 'none')
      assert.ok(await button(p, '当前会话更多操作').isVisible())
    }
    await size(p, 1152, 700)
    await button(p, '当前会话更多操作').click()
    const menu = p.locator('.session-menu-dialog')
    await menu.waitFor()
    // CHECK width-menu
    assert.equal(await css(menu.locator('.menu-grid').first(), 'gap'), '6px')
    // CHECK width-menu-frame
    assert.deepEqual(
      await Promise.all([
        css(menu.locator('.dialog-header'), 'paddingTop'),
        css(menu.locator('.session-menu-body'), 'paddingBottom'),
      ]),
      ['7px', '6px'],
    )
    await size(p, 1152, 701)
    assert.equal(await css(menu.locator('.menu-grid').first(), 'gap'), '6px')
    await size(p, 345, 620)
    await p.locator('.workspace.mobile-layout').waitFor()
    await tick(p)
    const resume = menu.locator('.all-actions [data-action=copyResume]')
    assert.equal(await css(resume, 'gap'), '3px')
    assert.equal(await css(resume, 'fontSize'), '12px')
    await size(p, 346, 620)
    await tick(p)
    assert.equal(await css(resume, 'gap'), '6px')
    assert.equal(await css(resume, 'fontSize'), '13px')
  }))

test('手机列表的批量控件、行内菜单、搜索和聊天头', () =>
  workbench(async ({ page: p, sessionRow, open }) => {
    const row = sessionRow('项目 A')
    const gutter = await p
      .locator('.sessions')
      .first()
      .evaluate((el) => getComputedStyle(el).getPropertyValue('--session-control-gutter').trim())
    // CHECK width-gutter
    assert.equal(gutter, '12px')
    // CHECK width-row
    assert.ok((await row.locator('.thread-row').boundingBox()).height >= 60)
    // CHECK width-tools
    assert.ok((await row.locator('.row-more').boundingBox()).width >= 28)
    assert.ok(await p.getByRole('textbox', { name: '搜索会话' }).isVisible())
    // CHECK width-filter
    assert.equal(await read(p, '.session-filters', 'paddingBottom'), '5px')
    // CHECK width-create-toggle
    assert.equal(await read(p, '.list-create-toggle', 'height'), '34px')
    await button(p, '批量管理').tap()
    // CHECK width-batch
    assert.equal(await read(p, '.batch-row-check', 'width'), '30px')
    assert.equal(await read(p, '.batch-row-check', 'minHeight'), '36px')
    await button(p, '关闭批量管理').tap()
    await open()
    // CHECK width-header
    assert.equal(await read(p, '.chat-header .chat-heading', 'minWidth'), '45px')
    await button(p, '当前会话更多操作').click()
    await button(p, '查找消息').click()
    // CHECK width-search
    assert.equal(await read(p, '.message-search', 'paddingLeft'), '8px')
  }, phone))
test('桌面普通行与置顶行有独立悬停反馈，已允许排序时指针变为抓取', () =>
  workbench(async ({ page: p, sessionRow }) => {
    const row = sessionRow('项目 A')
    const color = () => css(row, 'backgroundColor')
    const move = () => p.mouse.move(1200, 350)
    await move()
    const base = await color()
    await row.hover()
    // CHECK width-hover
    assert.notEqual(await color(), base)
    // CHECK width-drag
    assert.equal(await css(row.locator('.thread-row'), 'cursor'), 'grab')
    await row.locator('.row-more').click()
    await button(row, '置顶').click()
    await move()
    await p.waitForFunction(() => !!document.querySelector('.thread-entry.pinned'))
    const pinned = await color()
    await row.hover()
    // CHECK width-pinned
    assert.notEqual(await color(), pinned)
  }))
test('窄屏页签内边距和回复导航悬停反馈', async (t) => {
  const p = await component(t)
  await size(p, 760, 818)
  await mount(p, 'workspace/WorkspaceTabs.vue', {
    label: '页签',
    controls: 'panel',
    tabs: [{ id: 'one', label: '一' }],
    active: 'one',
  })
  // CHECK width-tabs
  assert.deepEqual(
    [await read(p, '.workspace-tabs', 'paddingLeft'), await read(p, '.workspace-tabs', 'gap')],
    ['14px', '4px'],
  )
  await mount(p, 'workspace/ReplyNavigation.vue', {
    reader: {
      progress: { value: 55 },
      jumpsIdle: { value: false },
      showTrack: { value: true },
      showLatest: { value: true },
      unseen: { value: 2 },
    },
  })
  for (const item of ['跳到回复开头', '跳到最新消息']) {
    const target = button(p, item)
    await p.mouse.move(0, 0)
    assert.equal(await css(target, 'opacity'), '0.68')
    await target.hover()
    // CHECK width-nav
    assert.equal(await css(target, 'opacity'), '1')
  }
})
