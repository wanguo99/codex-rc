import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, exact, probe, signal, until } from './terminal_probe.mjs'

const focused = (loc) => loc.evaluate((el) => document.activeElement === el)
async function generated(panel, step) {
  await signal(step)
  const count = step === 'sample' ? 3 : step === 'append' ? 5 : 7
  await until(() =>
    panel
      .locator('.xterm-rows')
      .evaluate((el, n) => el.textContent.replace(/\s/g, '').length === 188 + n, count),
  )
}
async function pointer(ctx, stream) {
  const { page, panel } = ctx
  const field = panel.locator('.xterm-helper-textarea')
  const row = panel.locator('.xterm-rows > div').filter({ hasText: 'YYY' }).first()
  const box = await row.boundingBox()
  const y = box.y + box.height / 2
  await page.mouse.move(box.x + 1, y)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width / 2, y, { steps: 7 })
  await page.mouse.up()
  await page.evaluate(() =>
    window.addEventListener(
      'contextmenu',
      (e) => {
        window.fixtureState.allowed = !e.defaultPrevented
      },
      { once: true },
    ),
  )
  await page.mouse.click(box.x + 10, y, { button: 'right' })
  check(
    'W23-227',
    (await page.evaluate(() => window.fixtureState.allowed && window.fixtureState.writes === 2)) &&
      (await field.evaluate(
        (el) => el.value.slice(el.selectionStart, el.selectionEnd).trim() === 'YYYZZWW',
      )) &&
      !stream.frames,
    '右键在已有选区上允许浏览器菜单，辅助框映射原选区，没有主动复制。未操作系统菜单',
  )
  await page.keyboard.press('Control+Shift+C')
  await until(() => page.evaluate(() => window.fixtureState.writes === 3))
  check(
    'W23-228',
    (await page.evaluate(() => window.fixtureState.interval)) &&
      !(await panel.locator('.copy-output').count()) &&
      !stream.frames,
    '已有选择时快捷键直接复制到本地模拟对象，未开快照或送出终端输入',
  )
}
async function desktop(ctx, stream) {
  const { page, panel, activate } = ctx
  const area = panel.getByLabel('终端输出', { exact: true })
  const field = panel.locator('.xterm-helper-textarea')
  const copy = button(panel, '复制选中')
  await field.focus()
  await page.keyboard.press('Control+Shift+C')
  await area.waitFor()
  const original = await area.evaluate(
    (el) =>
      el.readOnly &&
      el.value === 'X'.repeat(188) + '\nYYY' &&
      el.scrollTop + el.clientHeight >= el.scrollHeight - 1,
  )
  check(
    'W23-229',
    original &&
      !(await button(panel, '粘贴').count()) &&
      !(await button(panel, '恢复会话').count()) &&
      !stream.frames,
    '无选区时打开当前缓冲区只读快照。软折行拼回、硬换行保留，空行移除且隐藏写操作',
  )
  await area.focus()
  await area.evaluate((el) => el.setSelectionRange(0, 0))
  await activate(copy)
  await exact(panel, '请先选中要复制的内容').waitFor()
  check(
    'W23-233',
    (await area.isVisible()) &&
      (await page.evaluate(() => window.fixtureState.writes === 0)) &&
      !stream.frames,
    '空选区只提示选择内容，原快照保留，不写剪贴板',
  )
  await activate(button(panel, '全选'))
  check(
    'W23-231',
    (await area.evaluate(
      (el) => el.selectionStart === 0 && el.selectionEnd === el.value.length && el.readOnly,
    )) && !stream.frames,
    '全选只读快照覆盖全部生成内容，不输入远端',
  )
  await activate(copy)
  await exact(panel, '剪贴板不可用，请使用系统复制或粘贴。').waitFor()
  check(
    'W23-234',
    (await area.isVisible()) &&
      (await page.evaluate(() => window.fixtureState.writes === 1)) &&
      !stream.frames,
    '模拟剪贴板拒绝，提示系统操作，快照和终端连接保留',
  )
  await area.evaluate((el) => {
    el.focus()
    el.setSelectionRange(0, 0)
  })
  const box = await area.boundingBox()
  await page.mouse.move(box.x + 12, box.y + 17)
  await page.mouse.down()
  await page.mouse.move(box.x + 96, box.y + 17, { steps: 6 })
  await page.mouse.up()
  const selected = await area.evaluate((el) => {
    const n = el.selectionEnd - el.selectionStart
    window.fixtureState.selection = n
    return el.readOnly && n > 0 && n < 188 && /^X+$/.test(el.value.slice(el.selectionStart, el.selectionEnd))
  })
  check(
    'W23-230',
    selected && !(await panel.locator('.terminal-options').count()) && !stream.frames,
    '鼠标在只读快照中拖选一段，常规工具隐藏，没有终端输入',
  )
  await page.evaluate(() => {
    navigator.clipboard.writeText = async (text) => {
      const state = window.fixtureState
      state.writes++
      state.interval = state.writes === 2 ? text === 'X'.repeat(state.selection) : text.trim() === 'YYYZZWW'
    }
  })
  await activate(copy)
  await exact(panel, '已复制').waitFor()
  check(
    'W23-232',
    (await page.evaluate(() => window.fixtureState.writes === 2 && window.fixtureState.interval)) &&
      !stream.frames,
    '仅将选定区间复制到模拟对象，浏览器提示成功，未记录正文',
  )
  // A hidden xterm can postpone DOM painting until the snapshot closes.
  await page.evaluate(() => {
    window.fixtureState.binary = 0
    window.fixtureSocket.addEventListener('message', (e) => {
      if (e.data instanceof ArrayBuffer) window.fixtureState.binary += e.data.byteLength
    })
  })
  await signal('append')
  await page.waitForFunction(() => window.fixtureState.binary === 2)
  const unchanged = await area.evaluate((el) => el.value.endsWith('YYY'))
  await activate(button(panel, '返回终端'))
  await area.waitFor({ state: 'detached' })
  await until(() => focused(field))
  await panel.locator('.xterm-rows').filter({ hasText: 'YYYZZ' }).waitFor()
  check(
    'W23-235',
    unchanged &&
      (await panel.locator('.xterm-rows').filter({ hasText: 'YYYZZ' }).isVisible()) &&
      !stream.frames,
    '按钮退出冻结快照，重新聚焦终端，显示等待期间收到的新字节',
  )
  await page.keyboard.press('Control+Shift+C')
  await area.waitFor()
  await signal('finish')
  await page.waitForFunction(() => window.fixtureState.binary === 4)
  const frozen = await area.evaluate((el) => el.value.endsWith('YYYZZ'))
  await area.press('Escape')
  await area.waitFor({ state: 'detached' })
  await until(() => focused(field))
  await panel.locator('.xterm-rows').filter({ hasText: 'YYYZZWW' }).waitFor()
  check(
    'W23-236',
    frozen &&
      (await panel.locator('.xterm-rows').filter({ hasText: 'YYYZZWW' }).isVisible()) &&
      !stream.frames,
    'Escape 销毁快照并恢复终端焦点，显示第二次等待期间更新',
  )
  await pointer(ctx, stream)
}
async function mobile(ctx, stream) {
  const { panel, page } = ctx
  const line = panel.locator('.xterm-rows > div').first()
  const gesture = (kind) =>
    line.evaluate((row, action) => {
      const box = row.getBoundingClientRect()
      const point = { clientX: box.left + box.height * 1.5, clientY: box.top + box.height / 2 }
      const child = document.elementFromPoint(point.clientX, point.clientY)
      getSelection().removeAllRanges()
      const fire = (event, n) => {
        const ev = new Event(event, { bubbles: true })
        Object.defineProperty(ev, 'touches', { value: Array(n).fill(point) })
        child.dispatchEvent(ev)
      }
      fire('touchstart', action === 'multi' ? 2 : 1)
      if (action !== 'hold' && action !== 'multi') fire(action, 0)
      return (
        row.contains(child) && getSelection().isCollapsed && getComputedStyle(child).userSelect === 'text'
      )
    }, kind)
  for (const [id, kind] of [
    ['W23-238', 'touchmove'],
    ['W23-239', 'touchend'],
    ['W23-240', 'touchcancel'],
    ['W23-241', 'multi'],
  ]) {
    const started = await gesture(kind)
    await page.waitForTimeout(725)
    check(
      id,
      started &&
        (await page.evaluate(() => getSelection().isCollapsed && window.fixtureState.writes === 0)) &&
        !stream.frames,
      '合成 ' + kind + ' 后等待超过 650 毫秒，可选行没有生成新选区或字节。未操作系统选字控件',
    )
  }
  const held = await gesture('hold')
  await page.waitForTimeout(750)
  const capable = await page.evaluate(() => !!document.caretRangeFromPoint && !!getSelection().modify)
  if (capable)
    check(
      'W23-237',
      held && (await page.evaluate(() => /^X+$/.test(getSelection().toString().trim()))) && !stream.frames,
      '合成单指长按，浏览器最初未选中，650 毫秒后按词扩展。未验证真实系统选择柄',
    )
  else
    check(
      'FE9.selection.unavailable',
      held && (await page.evaluate(() => getSelection().isCollapsed)),
      '浏览器未提供按词扩展的所需接口，合成长按没有建立选区',
    )
  await line.dispatchEvent('touchend')
  const marked = await line.evaluate((row) => {
    const range = document.createRange()
    range.selectNodeContents(row)
    getSelection().removeAllRanges()
    getSelection().addRange(range)
    let hit = false
    row.addEventListener(
      'mousedown',
      () => {
        hit = true
      },
      { once: true },
    )
    const ev = new MouseEvent('mousedown', { bubbles: true, cancelable: true })
    row.dispatchEvent(ev)
    return !hit && ev.defaultPrevented && !getSelection().isCollapsed
  })
  check(
    'W23-242',
    marked && !(await panel.locator('.native-input:focus').count()) && !stream.frames,
    '长按后的兼容鼠标事件被取消并停止传播，已有选区保留，未唤起键盘',
  )
  const copied = await panel.locator('.xterm-rows').evaluate((rows) => {
    const first = rows.firstElementChild
    const last = [...rows.children].find((el) => el.textContent.includes('YYY'))
    const range = document.createRange()
    range.setStart(first, 0)
    range.setEnd(last, last.childNodes.length)
    getSelection().removeAllRanges()
    getSelection().addRange(range)
    const event = new Event('copy', { bubbles: true, cancelable: true })
    const data = new DataTransfer()
    Object.defineProperty(event, 'clipboardData', { value: data })
    first.dispatchEvent(event)
    return event.defaultPrevented && data.getData('text/plain').trim() === 'X'.repeat(188) + '\nYYY'
  })
  check(
    'W23-243',
    copied && !stream.frames,
    '仅合成页内区域 copy 事件。跨视觉行的软折行拼接，硬换行单独保留，写入模拟纯文本对象',
  )
  await generated(panel, 'append')
  await generated(panel, 'finish')
}
await probe(async (ctx) => {
  if (!ctx.enabled) return
  const stream = await attach(ctx)
  await generated(ctx.panel, 'sample')
  if (narrow) await mobile(ctx, stream)
  else await desktop(ctx, stream)
  check(
    'FE9.copy.counts',
    !stream.closed && !stream.frames && ctx.streams.length === 1 && (await confirmed(ctx)),
    '选区操作期间未发送任何终端输入，保持唯一连接',
  )
})
