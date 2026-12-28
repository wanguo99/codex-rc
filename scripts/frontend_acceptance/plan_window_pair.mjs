// The backing plan and settings come from the two real services. Selection,
// inert backgrounds and keyboard viewport bounds use page-local DOM probes.
import { narrow, button, check, pair, fixture } from './registry_fixture.mjs'
import { reader, exact, dialog, selectActive } from './plan_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
async function run(page, writes, activate) {
  const { plan, header, read, h088, requests, path, transcript } = await selectActive(page, activate)
  const count = () => requests.filter((q) => q.url().startsWith(h088)).length
  const safe = () => !writes.some((u) => u.startsWith(path + '/') && !u.startsWith(path + '/reading?'))
  const text = 'unsent window draft'
  const input = page.getByLabel('会话消息输入', { exact: true })
  const title = page.locator('.chat-heading h2')
  const message = exact(transcript, 'alpha paired message')
  const empty = exact(plan, '还没有方案')
  const compact = button(plan, '缩小工作计划')
  const refresh = button(plan, '刷新')
  const retained = async (n = 1) =>
    (await empty.isVisible()) &&
    (await header.getAttribute('aria-expanded')) === 'true' &&
    (await input.inputValue()) === text &&
    !(await page.locator('.workspace.chat-fullscreen').count()) &&
    count() === n &&
    safe()
  const chat = page.locator('.chat')
  await input.fill(text)
  await read('plan', () => activate(header))
  await empty.waitFor()
  if (narrow) await activate(compact)
  await plan.focus()
  await page.keyboard.press('ArrowDown')
  const pos = () => plan.evaluate((e) => [e.offsetTop, e.offsetLeft].join())
  const before = await pos()
  await refresh.focus()
  for (const k of ['Home', 'ArrowUp', 'ArrowLeft', 'ArrowDown', 'ArrowRight']) await page.keyboard.press(k)
  check(
    'W19-036',
    (await pos()) === before &&
      (await refresh.evaluate((e) => document.activeElement === e)) &&
      (await retained()),
    '移动浮窗后聚焦内层刷新按钮，按 Home 和四个方向键均未移动浮窗、转移焦点或刷新',
  )
  const handle = plan.locator('.task-title')
  const free = () => plan.evaluate((e) => !e.onpointermove && !e.onlostpointercapture && !e.ondragstart)
  for (const [target, button, isPrimary] of [
    [refresh, 0, true],
    [empty, 0, true],
    [handle, 2, true],
    [handle, 0, false],
  ]) {
    await target.dispatchEvent('pointerdown', { pointerId: 203, button, isPrimary })
    await plan.dispatchEvent('pointermove', { pointerId: 203, clientX: 320, clientY: 500 })
    check(
      'W19-029.' +
        (target === refresh ? 'button' : target === empty ? 'body' : isPrimary ? 'secondary' : 'pointer'),
      (await free()) && (await pos()) === before && (await retained()),
      '分别向标题栏按钮、正文、非左键和非主指针派发按下及移动，未安装拖动处理器，窗口位置不变',
    )
  }
  const rect = await handle.boundingBox()
  await plan.evaluate((el) =>
    el.addEventListener('pointerdown', (e) => (el.dataset.dragId = String(e.pointerId)), { once: true }),
  )
  await page.mouse.move(rect.x + 6, rect.y + 12)
  await page.mouse.down()
  await page.mouse.move(rect.x + 6, rect.y + 40, { steps: 4 })
  const bound = await plan.evaluate((el) => {
    const id = Number(el.dataset.dragId)
    delete el.dataset.dragId
    if (!el.hasPointerCapture(id)) return false
    el.dispatchEvent(new PointerEvent('lostpointercapture', { pointerId: id + 50 }))
    return !!el.onpointermove && !!el.onlostpointercapture && !!el.ondragstart && el.hasPointerCapture(id)
  })
  await page.mouse.move(rect.x + 6, rect.y + 68, { steps: 4 })
  await page.mouse.up()
  await page.mouse.move(rect.x + 8, rect.y + 80)
  await wait(60)
  const stop = await pos()
  await page.mouse.move(rect.x + 10, rect.y + 110)
  check(
    'W19-030',
    bound && stop !== before && (await free()) && (await pos()) === stop && (await retained()),
    '真实鼠标拖动标题时模拟其他指针失去捕获，原捕获仍在。释放当前指针后移除移动、丢失捕获和拖动处理器',
  )
  await plan.focus()
  await page.keyboard.press('Home')
  await refresh.focus()
  const selected = await message.evaluate((el) => {
    const r = document.createRange()
    r.selectNodeContents(el)
    const s = getSelection()
    s.removeAllRanges()
    s.addRange(r)
    el.click()
    return !s.isCollapsed && s.toString() === el.textContent
  })
  await title.dispatchEvent('click')
  check(
    narrow ? 'W19-745' : 'W19-742',
    selected &&
      (await page.evaluate(() => getSelection().toString() === 'alpha paired message')) &&
      (await retained()),
    '正文建立真实文字范围后向正文与标题派发背景点击，选区和原浮窗保留，未切换阅读布局',
  )
  const missing = await title.evaluate((el) => {
    getSelection().removeAllRanges()
    const saved = window.getSelection
    let reads = 0
    try {
      window.getSelection = () => {
        reads++
        return null
      }
      el.click()
    } finally {
      window.getSelection = saved
    }
    return reads > 0 && getSelection().isCollapsed
  })
  check(
    narrow ? 'W19-746' : 'W19-743',
    missing && (await retained()),
    '仅在标题点击时令 getSelection 返回空值。工作台未收起计划，恢复浏览器方法后选区已折叠',
  )
  const prevented = await title.evaluate((el) => {
    el.addEventListener('click', (e) => e.preventDefault(), { once: true })
    return !el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
  })
  check(
    'W19-756',
    prevented && (await retained()),
    '合成标题点击的默认行为已被取消，计划、草稿和阅读布局不变',
  )
  const node = await title.evaluate((el) => {
    const target = el.firstChild
    target.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
    return target.nodeType
  })
  check(
    'W19-757',
    node === 3 && (await retained()),
    '直接向标题文字节点派发冒泡点击，未触发浮窗收起，页面不抛异常',
  )
  for (const [tag, attr, value] of [
    ['button'],
    ['a'],
    ['input'],
    ['textarea'],
    ['select'],
    ['label'],
    ['summary'],
    ['div', 'contenteditable', 'false'],
    ['span', 'role', 'button'],
    ['span', 'role', 'switch'],
    ['span', 'role', 'link'],
    ['span', 'tabindex', '-1'],
  ]) {
    const hits = await title.evaluate(
      (el, [tag, attr, value]) => {
        const host = document.createElement(tag)
        if (attr) host.setAttribute(attr, value)
        el.append(host)
        let observed = false
        try {
          const target = ['input', 'select', 'textarea'].includes(tag)
            ? host
            : host.appendChild(document.createElement('span'))
          el.addEventListener('click', (e) => (observed = e.target === target), { once: true })
          target.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
          return observed
        } finally {
          host.remove()
        }
      },
      [tag, attr, value],
    )
    check(
      attr === 'tabindex' ? 'W19-759.negative' : 'W19-758.' + (attr || '') + (value || tag),
      hits && (await retained()),
      '仅在标题临时插入 ' + tag + (attr ? ' ' + attr + '=' + value : '') + '，控件或内层图标冒泡后原计划保留',
    )
  }
  if (!narrow) {
    const separator = page.getByRole('separator', { name: '调整会话列表宽度' })
    await activate(separator)
    check(
      'W19-759.separator',
      (await separator.getAttribute('tabindex')) === '0' && (await retained()),
      '点击真实可聚焦分隔条，浮窗未收起',
    )
  }
  const models = page.getByRole('button', { name: /^模型与权限：/ })
  await activate(models)
  const settings = dialog(page, '模型与权限设置')
  await settings.waitFor()
  const suspended = page.locator('.session-layers[inert] .plan-window')
  await title.dispatchEvent('click')
  const hidden =
    (await suspended.count()) === 1 &&
    (await suspended.isHidden()) &&
    (await chat.evaluate((e) => e.inert)) &&
    (await settings.isVisible()) &&
    safe()
  await activate(button(settings, '关闭模型与权限设置'))
  await empty.waitFor()
  const restored = await retained()
  await activate(title)
  await plan.waitFor({ state: 'detached' })
  check(
    narrow ? 'W19-747' : 'W19-744',
    hidden && restored && !(await page.locator('.session-layers').count()) && safe() && count() === 1,
    '模型弹窗实际打开后向 inert 背景派发点击，隐藏计划仍挂载。关闭弹窗恢复原视图，无重读，再点标题才关闭',
  )
  if (!narrow) return
  await read('plan', () => activate(header))
  await empty.waitFor()
  await activate(compact)
  await activate(input)
  for (const height of [390, 220]) {
    await page.evaluate((h) => {
      Object.defineProperty(visualViewport, 'height', { configurable: true, value: h })
      visualViewport.dispatchEvent(new Event('resize'))
    }, height)
    await page.waitForFunction(
      (h) =>
        document.documentElement.classList.contains('rc-keyboard-open') &&
        parseFloat(document.documentElement.style.getPropertyValue('--app-height')) === h,
      height,
    )
    const bounds = await page.locator('.plan-layer').evaluate((el, height) => {
      const r = el.getBoundingClientRect(),
        windowRect = el.querySelector('.plan-window').getBoundingClientRect()
      const top = r.y
      return [top, r.height, windowRect.bottom, Math.max(72, height - top - 174)]
    }, height)
    check(
      'W19-039.' + height,
      bounds[0] >= 8 &&
        Math.abs(bounds[1] - bounds[3]) < 1 &&
        bounds[2] <= bounds[1] + bounds[0] + 1 &&
        (await retained(2)),
      '模拟可视高度 ' + height + ' 像素，浮窗层按应用高度减安全区与输入区 174 像素，最低上限 72 像素',
    )
  }
  await page.evaluate(() => {
    delete visualViewport.height
    visualViewport.dispatchEvent(new Event('resize'))
  })
  await page.waitForFunction(() => !document.documentElement.classList.contains('rc-keyboard-open'))
  const list = page.locator('.sessions'),
    rail = page.locator('.tool-rail')
  const invisible =
    (await list.evaluate((el) => el.inert)) &&
    (await list.isHidden()) &&
    !(await rail.count()) &&
    !(await button(page, '展开导航侧栏').count()) &&
    (await retained(2))
  await activate(button(page, '返回会话列表'))
  await plan.waitFor({ state: 'detached' })
  check(
    'W19-761',
    invisible &&
      (await list.isVisible()) &&
      !(await list.evaluate((el) => el.inert)) &&
      (await button(page, '展开导航侧栏').isVisible()) &&
      count() === 2 &&
      safe(),
    '手机聊天态隐藏会话列表且设置 inert，无可用工具栏或导航入口。明确返回后计划已卸下，列表及导航入口重新出现',
  )
  await activate(button(page, '展开导航侧栏'))
  const scrim = page.locator('.rail-scrim')
  await scrim.waitFor()
  const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
  await row.locator('.thread-row').dispatchEvent('click')
  await read('plan', () => page.locator('.chat-header .plan-toggle').dispatchEvent('click'))
  await suspended.waitFor({ state: 'attached' })
  const covered =
    (await suspended.isHidden()) && (await chat.evaluate((e) => e.inert)) && (await scrim.isVisible())
  await title.dispatchEvent('click')
  await page.locator('.rail-brand .brandmark').dispatchEvent('click')
  await wait(90)
  const guarded =
    covered && (await suspended.count()) === 1 && (await suspended.isHidden()) && (await scrim.isVisible())
  await scrim.tap({ position: { x: 374, y: 460 } })
  await empty.waitFor()
  check(
    'W19-019',
    covered && (await retained(3)),
    '使用隔离事件模拟抽屉和计划同时挂载，工作台设置 inert 并隐藏计划，关闭抽屉后恢复，无重复读取',
  )
  await activate(title)
  await plan.waitFor({ state: 'detached' })
  check(
    'W19-762',
    guarded && count() === 3 && safe(),
    '抽屉打开期间向背景标题和工具栏标志派发合成点击，保留隐藏的计划，解除遮挡后点击普通标题才收起',
  )
}
await pair(() => fixture(narrow, run, reader.permit))
