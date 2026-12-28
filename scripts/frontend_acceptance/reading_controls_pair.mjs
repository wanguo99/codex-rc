// Only temporary DOM controls and clicks are synthetic. The catalog, selected
// transcript and unanswered question come through the paired HTTP and WSS APIs.
import assert from 'node:assert/strict'
import { api, button, check, fixture, login, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const draft = 'reading fixture only'
const tick = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))

async function scaledDrawer(page, activate) {
  const width = await page.evaluate(() => innerWidth)
  const drawer = page.getByRole('dialog', { name: '导航侧栏', exact: true })
  await activate(button(page, '展开导航侧栏'))
  const owner = drawer.getByRole('button', { name: /用户账户菜单$/ })
  await activate(owner)
  const menu = drawer.getByRole('menu', { name: '用户账户菜单', exact: true })
  await menu.waitFor()
  await page.evaluate(() => {
    const rect = { scale: 1.25, width: 290, height: 350, offsetLeft: 24, offsetTop: 16 }
    for (const [key, value] of Object.entries(rect))
      Object.defineProperty(visualViewport, key, { value, configurable: true })
    for (const kind of ['resize', 'scroll']) visualViewport.dispatchEvent(new Event(kind))
  })
  await page.waitForFunction(() => {
    const menu = document.querySelector('.account-popup')?.getBoundingClientRect(),
      rail = document.querySelector('.rail-drawer')?.getBoundingClientRect()
    return (
      menu &&
      rail &&
      rail.left >= 24 &&
      rail.right <= 314 &&
      rail.top >= 16 &&
      rail.bottom <= 366 &&
      menu.left >= rail.left &&
      menu.right <= rail.right
    )
  })
  check(
    'W07-065',
    await page.evaluate((w) => w === innerWidth && visualViewport.scale === 1.25, width),
    '合成可视区缩放与偏移后布局宽度保持，抽屉和账户菜单在可视区内',
  )
  await page.evaluate(() => {
    for (const key of ['scale', 'width', 'height', 'offsetLeft', 'offsetTop']) delete visualViewport[key]
    for (const kind of ['resize', 'scroll']) visualViewport.dispatchEvent(new Event(kind))
  })
  await page.keyboard.press('Escape')
  await menu.waitFor({ state: 'detached' })
  await page.keyboard.press('Escape')
  await drawer.waitFor({ state: 'detached' })
}

// Observe actual propagation independently of visible state. Restore the exact
// DOM and selection even if the browser does not support the temporary click.
function probe({ kind, tag = 'span', attr, value, raw = false }) {
  const transcript = document.querySelector('.chat .transcript')
  const wrap = transcript.parentElement
  const workspace = transcript.closest('.workspace')
  const title = document.querySelector('.chat-heading')
  const node = document.createElement(tag)
  if (attr) node.setAttribute(attr, value)
  const leaf = document.createElement('span')
  leaf.textContent = 'click fixture'
  if (!raw) node.append(leaf)
  transcript.append(node)
  let target = raw ? node : leaf
  const sel = window.getSelection(),
    original = window.getSelection
  sel.removeAllRanges()
  const marks = []
  const registrations = []
  const watch = (el, name) => {
    const fn = (event) => {
      marks.push(name)
      if (el === wrap) {
        if (kind === 'stop') event.stopPropagation()
        if (kind === 'prevent') event.preventDefault()
        if (kind === 'removed') node.remove()
      }
    }
    el.addEventListener('click', fn)
    registrations.push(() => el.removeEventListener('click', fn))
  }
  watch(transcript, 'body')
  watch(wrap, 'wrapper')
  watch(workspace, 'workspace')
  try {
    switch (kind) {
      case 'root':
        target = transcript
        break
      case 'text':
        target = leaf.firstChild
        break
      case 'shell':
        target = wrap
        break
      case 'list':
        target = document.querySelector('.workspace .sessions')
        break
      case 'brand':
        target = document.querySelector('.tool-rail .brandmark')
        break
      case 'header':
        target = title
        break
      case 'selection':
      case 'external': {
        const range = document.createRange()
        range.selectNodeContents(kind === 'external' ? title : leaf)
        sel.addRange(range)
        break
      }
      case 'unavailable':
        window.getSelection = () => null
        break
    }
    const event = new MouseEvent('click', { bubbles: kind !== 'root', cancelable: true })
    const selected = sel.toString()
    target.dispatchEvent(event)
    return {
      path: marks.join(),
      cancelled: event.defaultPrevented,
      detached: !target.isConnected,
      selected: selected.length > 0 && !sel.isCollapsed && sel.toString() === selected,
      element: event.target instanceof Element,
      tabindex: transcript.tabIndex,
    }
  } finally {
    for (const release of registrations) release()
    window.getSelection = original
    sel.removeAllRanges()
    node.remove()
  }
}

async function exercise(touch, page, writes, activate, select) {
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const item = (await (await targets).json()).items[0]
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  const base = api + 'targets/' + encodeURIComponent(item.id)
  const path = select(base, await row.getAttribute('data-thread-id'))
  if (touch) await scaledDrawer(page, activate)
  await activate(row.locator('.thread-row'))
  const message = page.locator('.chat .transcript').getByText('alpha paired message', { exact: true })
  await message.waitFor()
  const input = page.getByLabel('会话消息输入', { exact: true }),
    full = page.locator('.workspace.chat-fullscreen')
  const dock = page.locator('.interaction-dock')
  const stack = page.locator('.interaction-window-stack')
  await stack.waitFor()
  if (!(await dock.isVisible())) await activate(button(stack, '查看'))
  await dock.waitFor()
  assert.ok((await dock.innerText()).includes('Which value?'))
  await input.fill(draft)
  const unchanged = async (event) => {
    const observed = await page.evaluate(probe, event)
    await tick(page)
    assert.ok((await dock.isVisible()) && (await dock.innerText()).includes('Which value?'))
    assert.equal(await full.count(), 0)
    assert.equal(await input.inputValue(), draft)
    return observed
  }
  const complete = 'body,wrapper,workspace'
  if (touch) {
    check(
      'W07-400',
      (await unchanged({ kind: 'root' })).path === 'body',
      '消息区根节点的非冒泡点击只到自身，前台问题和草稿保留',
    )
    check(
      'W07-401',
      (await unchanged({ kind: 'stop' })).path === 'body,wrapper',
      '外层中止传播，工作台没有收到，未切换布局',
    )
    const cancelled = await unchanged({ kind: 'prevent' })
    check(
      'W07-402',
      cancelled.path === complete && cancelled.cancelled,
      '外层取消默认后事件到达工作台，不处理阅读点击',
    )
    const text = await unchanged({ kind: 'text' })
    check('W07-403', text.path === complete && !text.element, '目标是文本节点，已冒泡到工作台，布局未变')
    const gone = await unchanged({ kind: 'removed' })
    check('W07-404', gone.path === complete && gone.detached, '目标在冒泡期间移除，工作台收到事件但未再切换')
    check(
      'W07-405',
      (await unchanged({ kind: 'header' })).path === 'workspace',
      '手机标题文字不属于正文，保留编辑草稿',
    )
  } else {
    check('W07-406', (await unchanged({ kind: 'header' })).path === 'workspace', '桌面标题点击不收起待办')
    check(
      'W07-407',
      (await unchanged({ kind: 'list' })).path === 'workspace',
      '列表容器自身的点击到达工作台，未收起待办',
    )
    check('W07-408', (await unchanged({ kind: 'brand' })).path === 'workspace', '桌面品牌标记点击不收起待办')
    check(
      'W07-409',
      (await unchanged({ kind: 'shell' })).path === 'wrapper,workspace',
      '消息外壳自身收到点击，滚动区未收到，前台问题仍在',
    )
  }
  const body = await unchanged({ kind: 'selection' })
  check('W07-410', body.path === complete && body.selected, '消息内临时正文选区保持不变，问题卡片和布局仍在')
  const outside = await unchanged({ kind: 'external' })
  check('W07-411', outside.path === complete && outside.selected, '标题区选区也阻止正文阅读切换，待办不消失')
  check(
    'W07-412',
    (await unchanged({ kind: 'unavailable' })).path === complete,
    '模拟暂时无法读取窗口选区，保留原布局与待办',
  )
  for (const [id, tag, attr, value, raw] of [
    ['W07-413', 'button'],
    ['W07-414', 'a'],
    ['W07-415', 'input', null, null, true],
    ['W07-416', 'textarea', null, null, true],
    ['W07-417', 'select', null, null, true],
    ['W07-418', 'label'],
    ['W07-419', 'summary'],
    ['W07-420', 'span', 'contenteditable', 'true'],
    ['W07-421', 'span', 'role', 'button'],
    ['W07-422', 'span', 'role', 'switch'],
    ['W07-423', 'span', 'role', 'link'],
    ['W07-424', 'span', 'tabindex', '0'],
    ['W07-425', 'span', 'tabindex', '-1'],
  ]) {
    const observed = await unchanged({ kind: 'control', tag, attr, value, raw })
    check(
      id,
      observed.path === complete && observed.element && !observed.cancelled && observed.tabindex === 0,
      '临时正文控件 ' +
        tag +
        (attr ? '[' + attr + '=' + value + ']' : '') +
        ' 的冒泡未取消，前台待办、布局和草稿均保留',
    )
  }
  // Positive control: the same handler must dismiss the card for ordinary text,
  // without crossing the answer boundary or switching mobile layout at once.
  await message.dispatchEvent('click')
  await dock.waitFor({ state: 'detached' })
  check(
    'FE2.reader.dismiss',
    !(await full.count()) && (await input.inputValue()) === draft,
    '同一消息正文正常点击确实收起前台问题，未答复，未同时切换阅读布局',
  )
  if (touch) {
    await message.dispatchEvent('click')
    await full.waitFor()
    await message.dispatchEvent('click')
    await full.waitFor({ state: 'detached' })
    assert.equal(await input.inputValue(), draft)
  } else {
    await page.locator('.chat .transcript').dispatchEvent('click')
    await tick(page)
    check(
      'W07-426',
      !(await full.count()) && (await input.isVisible()),
      '桌面点击滚动区自身留白，保持普通布局',
    )
    await activate(button(page, '窗口内全屏'))
    await full.waitFor()
    await message.click()
    check(
      'W07-427',
      (await full.isVisible()) && (await input.isVisible()),
      '桌面全屏后点击正文，输入区和全屏布局仍在',
    )
  }
  check(
    'FE2.reader.scope',
    writes.every(
      (url) =>
        url === api + 'auth/login' || url === base + '/preferences' || url.startsWith(path + '/reading?'),
    ) && (await input.inputValue()) === draft,
    '仅登录及阅读标记写操作，未对提问或会话执行动作，保留未发送草稿',
  )
}
await pair(async () => {
  for (const touch of [true, false]) {
    const { select, permit } = readerAccess()
    await fixture(touch, (page, writes, activate) => exercise(touch, page, writes, activate, select), permit)
  }
})
