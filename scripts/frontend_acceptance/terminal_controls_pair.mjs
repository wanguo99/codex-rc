import assert from 'node:assert/strict'
import { button, check, narrow } from './registry_fixture.mjs'
import { attach, confirmed, probe, signal, until } from './terminal_probe.mjs'

const focused = (el) => el.evaluate((v) => v === document.activeElement)
const marker = (panel, token) =>
  panel.locator('.xterm-rows').evaluate((node, flag) => node.textContent.includes(flag), token)
async function scroll(el, fraction = 0) {
  return el.evaluate((node, limit) => {
    const frame = node.closest('.ssh-terminal')
    const rect = frame.getBoundingClientRect()
    const style = getComputedStyle(node)
    const height = node.getBoundingClientRect().height
    const before = node.scrollTop
    node.scrollTop = node.scrollHeight
    return (
      style.overflowY === 'auto' &&
      node.scrollTop > before &&
      node.scrollTop + node.clientHeight >= node.scrollHeight - 1 &&
      (!limit || height <= rect.height * limit + 1)
    )
  }, fraction)
}
async function snapshot(ctx, s) {
  const { panel, page, activate } = ctx
  const field = panel.locator('.xterm-helper-textarea')
  await field.focus()
  await page.keyboard.press('Control+Shift+C')
  const area = panel.locator('.copy-output')
  await area.waitFor()
  await page.setViewportSize({ width: 390, height: 844 })
  const menu = button(panel, '终端 1 管理')
  await menu.waitFor()
  const isolated = async () =>
    (await area.evaluate((el) => el.readOnly && el.value === 'FX')) &&
    !(await panel.locator('.terminal-options,.terminal-keyboard').count()) &&
    (await button(panel, '复制选中').isVisible())
  await activate(menu)
  assert.ok((await isolated()) && (await menu.getAttribute('aria-expanded')) === 'true')
  await page.evaluate(() => {
    window.fixtureSocket.addEventListener('message', (e) => {
      if (typeof e.data !== 'string') window.fixtureState.arrived = true
    })
  })
  await signal('sample')
  await until(() => page.evaluate(() => window.fixtureState.arrived))
  await activate(menu)
  check(
    'W23-673',
    (await isolated()) && (await menu.getAttribute('aria-expanded')) === 'false' && !s.frames,
    '桌面只读快照缩至紧凑宽度，管理按钮再次操作后复位仍保留原快照和选字工具，不露出管理区或输入键',
  )
  await activate(menu)
  await activate(button(panel, '返回终端'))
  await area.waitFor({ state: 'detached' })
  await until(() => marker(panel, 'FXZZ'))
  check(
    'W23-674',
    (await focused(panel)) &&
      (await marker(panel, 'FXZZ')) &&
      (await panel.locator('.terminal-options').isVisible()) &&
      (await panel.locator('.terminal-keyboard.read').isVisible()) &&
      !s.closed &&
      !s.frames &&
      ctx.streams.length === 1,
    '保留管理展开状态退出快照，屏幕出现冻结期间追加的合成标记，阅读键盘与管理区恢复，焦点交还原面板',
  )
}
async function regular(ctx, s) {
  const { panel, activate } = ctx
  const key = (k) => button(panel, k),
    tap = (k) => activate(key(k))
  const screen = panel.locator('.screen')
  const native = panel.locator('.native-input')
  const bar = key('终端 1 管理')
  const expanded = async () => (await bar.getAttribute('aria-expanded')) === 'true'
  const read = async () =>
    (await panel.locator('.terminal-keyboard.read').isVisible()) && !(await focused(native))
  await tap('系统键盘')
  for (const [id, name] of [
    [386, 'pointerdown'],
    [387, 'mousedown'],
  ]) {
    const prevented = await bar.evaluate((el, t) => {
      const ev = new (t === 'pointerdown' ? PointerEvent : MouseEvent)(t, { bubbles: true, cancelable: true })
      el.dispatchEvent(ev)
      return ev.defaultPrevented
    }, name)
    check(
      'W23-' + id,
      prevented && !(await expanded()) && (await focused(native)) && !s.frames,
      '合成管理按钮 ' + name + '，只取消默认失焦，不展开管理区或输入',
    )
  }
  await screen.tap()
  check(
    'W23-392',
    (await focused(native)) && (await panel.locator('.terminal-keyboard.system').isVisible()) && !s.frames,
    '系统输入模式轻点屏幕，原生字段保持焦点',
  )
  await tap('Ctrl')
  await native.evaluate((el) => {
    el.value = 'k'
  })
  await activate(bar)
  check(
    'W23-389',
    (await read()) && (await expanded()) && (await native.inputValue()) === '' && !s.frames,
    '系统键盘有暂存和 Ctrl 时展开管理区，取消焦点与暂存，回到阅读且未写入。本项未制造候选计时器',
  )
  await screen.tap()
  check(
    'W23-390',
    !(await expanded()) && (await read()) && !s.closed && ctx.streams.length === 1,
    '管理区打开时轻点屏幕关闭管理，不聚焦系统字段或另开终端',
  )
  await screen.tap()
  check(
    'W23-391',
    !(await expanded()) && (await read()) && !s.frames,
    '阅读模式轻点屏幕保持阅读，未开启系统键盘',
  )
  await tap('命令键盘')
  await tap('更多按键')
  await tap('Alt')
  await tap('123')
  await screen.tap()
  check(
    'W23-393',
    (await key('ABC').isVisible()) &&
      (await key('Alt').getAttribute('aria-pressed')) === 'true' &&
      !(await focused(native)),
    '命令模式轻点屏幕，符号页和待用 Alt 保留，没有打开原生字段',
  )
  await activate(bar)
  const reset = (await read()) && (await expanded())
  await tap('命令键盘')
  check(
    'W23-388',
    reset &&
      (await key('k').isVisible()) &&
      !(await key('Alt').count()) &&
      (await key('Ctrl').getAttribute('aria-pressed')) === 'false' &&
      (await key('更多按键').getAttribute('aria-expanded')) === 'false' &&
      !s.frames,
    '点管理收回命令键盘与修饰，重开只显示初始小写页与主行',
  )
  await tap('收起键盘')
}
async function preview(ctx, s) {
  const { page, panel, activate } = ctx
  const box = panel.locator('.paste')
  const text = box.locator('pre')
  const field = panel.locator('.native-input')
  async function start() {
    await activate(button(panel, '系统键盘'))
    await field.evaluate((el) => {
      const e = new Event('paste', { bubbles: true, cancelable: true })
      Object.defineProperty(e, 'clipboardData', {
        value: { getData: (k) => (k === 'text/plain' ? 'k\n'.repeat(48) : '') },
      })
      el.dispatchEvent(e)
    })
    await box.waitFor()
  }
  await start()
  check(
    'W23-359',
    (await scroll(text)) &&
      (await text.evaluate(
        (el) =>
          el.textContent === 'k\n'.repeat(48) &&
          el.clientHeight <= 150 &&
          el.clientHeight <= innerHeight * 0.28 + 1,
      )) &&
      !s.frames,
    '程序滚动长预览至末尾，换行和原始长度保留，预览区限高，无终端输入',
  )
  await activate(button(box, '取消'))
  await start()
  await page.setViewportSize({ width: 640, height: 170 })
  await until(() => panel.evaluate((el) => el.clientHeight <= 172))
  const visible = () =>
    box.evaluate((el) => {
      const b = el.getBoundingClientRect(),
        key = el.querySelector('.confirm').getBoundingClientRect()
      return key.top >= b.top && key.bottom <= b.bottom
    })
  const hidden = !(await visible())
  const reached =
    (await scroll(box)) && (await visible()) && (await text.evaluate((el) => el.scrollTop === 0))
  await activate(button(box, '取消'))
  await box.waitFor({ state: 'detached' })
  check(
    'W23-361',
    hidden && reached && !s.frames && (await focused(panel)),
    '640 × 170 横屏内程序滚动粘贴确认框，底部按钮从裁切变为完整可见，内层原文仍在开头，取消恢复焦点',
  )
  await page.setViewportSize({ width: 390, height: 844 })
}
async function inventory(ctx, s) {
  const { page, panel, activate } = ctx
  await activate(button(panel, '刷新终端状态'))
  await until(() => s.rows?.length === 4)
  await page.setViewportSize({ width: 320, height: 440 })
  await activate(panel.locator('.inventory summary'))
  const rows = panel.locator('.inventory-rows')
  const options = panel.locator('.terminal-options')
  const dir = panel.locator('.tools span[title]')
  const before = s.sent.join()
  const fits = await scroll(options, 0.45)
  check(
    'W23-405',
    fits &&
      (await dir.evaluate(
        (el) => getComputedStyle(el).whiteSpace === 'normal' && el.title.length > 180 && el.offsetHeight > 60,
      )) &&
      (await panel
        .locator('.manage-row')
        .evaluate((el) => getComputedStyle(el).overflowWrap === 'anywhere')) &&
      (await panel.locator('.screen').isVisible()) &&
      s.sent.join() === before &&
      !s.frames,
    '长合成目录可换行，滚动至管理区底部，高度最多占面板 45%，仍保留终端显示空间，无额外请求',
  )
  await rows.hover()
  await page.mouse.wheel(0, 400)
  await until(() =>
    rows.evaluate((el) => el.scrollTop > 0 && el.scrollHeight <= el.clientHeight + el.scrollTop + 1),
  )
  check(
    'W23-360',
    (await rows.evaluate(
      (el) =>
        el.childElementCount === 5 &&
        el.clientHeight <= Math.min(136, innerHeight * 0.18) + 1 &&
        el.scrollHeight <= el.clientHeight + el.scrollTop + 1,
    )) &&
      (await button(panel, '终端 1').getAttribute('aria-pressed')) === 'true' &&
      s.sent.join() === before &&
      ctx.streams.length === 1 &&
      !s.frames,
    '窄屏模拟鼠标滚轮，已展开的四槽清单在限定高度内显示末尾，没有切换或刷新槽位',
  )
  await page.setViewportSize({ width: 390, height: 844 })
}
async function slots(ctx, s) {
  const { page, panel, header, activate } = ctx
  const menu = (i) => button(panel, '终端 ' + i + ' 管理')
  for (let i = 1; i <= 4; i++) {
    if (i > 1) {
      await activate(menu(i - 1))
      await activate(button(panel, '终端 ' + i))
      await until(() => ctx.streams[i - 1]?.status.length)
    }
    const current = ctx.streams[i - 1],
      bar = menu(i)
    assert.equal(await bar.getAttribute('aria-expanded'), 'false')
    await activate(bar)
    check(
      'W23-' + (378 + (i - 1) * 2),
      (await bar.getAttribute('aria-expanded')) === 'true' &&
        (await button(panel, '断开终端').isVisible()) &&
        (await button(panel, '终端 ' + i).getAttribute('aria-pressed')) === 'true' &&
        (await panel.locator('.inventory summary').isVisible()) &&
        (await panel.locator('.tools span[title]').isVisible()) &&
        (await panel.locator('.manage-row span').textContent()) ===
          (await panel.locator('header strong').getAttribute('title')) &&
        !current.closed &&
        current.readySlot === i &&
        !current.frames,
      '开启第 ' + i + ' 槽管理，当前槽、主机、目录、断开与状态入口可见，原连接仍在',
    )
    if (i === 1) await inventory(ctx, s)
    await activate(bar)
    check(
      'W23-' + (379 + (i - 1) * 2),
      (await bar.getAttribute('aria-expanded')) === 'false' &&
        !(await panel.locator('.terminal-options').count()) &&
        (await panel.locator('.terminal-keyboard.read').isVisible()) &&
        ctx.streams.length === i &&
        ctx.streams.every((x) => !x.closed && !x.frames),
      '收起第 ' + i + ' 槽管理，回到阅读模式，所有已打开槽位仍连接，无新增输入',
    )
  }
  await activate(menu(4))
  await activate(button(panel, '终端 1'))
  await menu(1).waitFor()
  await page.evaluate(() => window.originalTerminal.close())
  await panel.locator('.notice').waitFor()
  await until(() => s.closed)
  await page.setViewportSize({ width: 280, height: 180 })
  await until(() => panel.evaluate((el) => el.clientHeight <= 182))
  check(
    'W23-406',
    (await scroll(panel.locator('.notice'), 0.25)) && ctx.streams.length === 4 && !s.frames,
    '紧凑横屏下断线提示在面板 25% 高度内独立滚动，未触发重连或新建',
  )
  await page.setViewportSize({ width: 390, height: 844 })
  const before = s.sent.join()
  await activate(button(panel.locator('header'), '断开终端'))
  await panel.waitFor({ state: 'hidden' })
  await until(() => page.evaluate(() => !history.state?.terminalPage))
  check(
    'W23-399',
    (await focused(header)) &&
      s.sent.join() === before &&
      !s.sent.includes('end') &&
      ctx.streams.slice(1).every((x) => !x.closed && !x.frames) &&
      (await confirmed(ctx)),
    '标题栏断开已报错的第一槽，焦点和历史还原，不发送 close 或 end，其他三槽均保持',
  )
}
async function run(ctx) {
  const { header, page, panel } = ctx
  await header.focus()
  const first = await attach(ctx)
  await until(() => first.status[0]?.state === 'idle')
  await page.evaluate(() => {
    window.originalTerminal = window.fixtureSocket
  })
  await signal('choose')
  await until(() => marker(panel, 'FX'))
  if (!narrow) return snapshot(ctx, first)
  await signal('sample')
  await regular(ctx, first)
  await preview(ctx, first)
  await slots(ctx, first)
}
await probe(run)
