import assert from 'node:assert/strict'
import { button, check, narrow } from './registry_fixture.mjs'
import { confirmed, probe, signal, until } from './terminal_probe.mjs'

async function mobile(ctx, s) {
  const { panel } = ctx
  const rows = panel.locator('.xterm-rows')
  for (const n of [334, 335, 336, 337]) {
    const ok = await rows.evaluate((list, n) => {
      const first = list.firstElementChild
      const next = first.nextElementSibling
      const outside = list.parentElement
      const selection = getSelection()
      const range = document.createRange()
      selection.removeAllRanges()
      range.setStart(first, 0)
      if (n === 334) range.collapse(true)
      else if (n === 335) range.setEnd(outside, outside.childNodes.length)
      else range.setEnd(next, next.childNodes.length)
      selection.addRange(range)
      const selected = selection.getRangeAt(0)
      const valid =
        first.textContent.startsWith('XY') &&
        next.textContent.startsWith('Z') &&
        (n === 334 ? selection.isCollapsed : !selection.isCollapsed) &&
        list.contains(selected.startContainer) &&
        list.contains(selected.endContainer) === (n !== 335)
      const probe = new Event('copy', { bubbles: true, cancelable: true })
      let calls = 0,
        matched = false,
        arrived = false
      const a = first.textContent,
        b = next.textContent
      const put = {
        setData(type, value) {
          calls++
          matched =
            type === 'text/plain' &&
            value === a + '\n' + b &&
            a.trim() === 'XY' &&
            b.trim() === 'Z' &&
            a.trimEnd().length < a.length &&
            b.trimEnd().length < b.length
        },
      }
      Object.defineProperty(probe, 'clipboardData', { value: n === 336 ? null : put })
      const seen = () => {
        arrived = true
      }
      document.addEventListener('copy', seen)
      first.dispatchEvent(probe)
      document.removeEventListener('copy', seen)
      selection.removeAllRanges()
      return (
        valid &&
        (n === 337
          ? probe.defaultPrevented && !arrived && calls === 1 && matched
          : !probe.defaultPrevented && arrived && calls === 0)
      )
    }, n)
    check(
      'W23-' + n,
      ok && !s.frames && s.sent.join() === 'open' && ctx.streams.length === 1,
      [
        '折叠选择保持默认复制',
        '选择一端跨出显示行，保持默认复制',
        '完整选区没有剪贴板对象，保持默认复制',
        '完整选择两行，保留两行真实尾部空白和硬换行，只写入一次纯文本',
      ][n - 334] + '。仅 DOM 选区、合成复制事件及内存替身，终端无输入',
    )
  }
}
async function desktop(ctx, s) {
  const { panel, page, activate } = ctx
  const area = panel.locator('.copy-output')
  await panel.locator('.xterm-helper-textarea').focus()
  await page.keyboard.press('Control+Shift+C')
  await area.waitFor()
  await area.evaluate((el) => {
    const fx = window.fixtureState
    navigator.clipboard.writeText = async (text) => {
      fx.writes++
      fx.only = text === 'XY'
    }
    el.focus()
    el.setSelectionRange(0, 2)
    document.addEventListener(
      'mousedown',
      (e) => {
        fx.prevented = e.defaultPrevented
      },
      { once: true },
    )
  })
  const copy = button(panel, '复制选中')
  await copy.hover()
  await page.mouse.down()
  const pending = await area.evaluate(
    (el) =>
      el === document.activeElement &&
      el.readOnly &&
      el.selectionStart === 0 &&
      el.selectionEnd === 2 &&
      window.fixtureState.prevented &&
      !window.fixtureState.writes,
  )
  await page.mouse.up()
  await until(() => page.evaluate(() => window.fixtureState.writes === 1))
  check(
    'W23-356',
    pending && (await page.evaluate(() => window.fixtureState.only)) && !s.frames && !s.closed,
    '桌面鼠标按下复制时阻止默认失焦，完整保留只读区焦点与选区，松开后才将已选标记交给模拟剪贴板',
  )
  await activate(button(panel, '返回终端'))
  await area.waitFor({ state: 'detached' })
}
async function run(ctx) {
  const { header, panel, page, activate } = ctx
  await header.focus()
  await header.evaluate((el) => {
    const fx = window.fixtureState
    fx.opener = el
    fx.returned = 0
    const original = el.focus
    el.focus = function (...args) {
      fx.returned++
      return original.apply(this, args)
    }
    el.addEventListener(
      'click',
      () => {
        fx.pressed = document.activeElement === el
      },
      { once: true },
    )
  })
  await page.keyboard.press('Enter')
  await panel.waitFor()
  await until(() => ctx.streams[0]?.received.includes('ready'))
  const s = ctx.streams[0]
  assert.ok(s.scope && s.size && s.persistent && !s.frames)
  await signal('sample')
  await until(() => panel.locator('.xterm-rows').evaluate((el) => el.textContent.includes('Z')))
  if (narrow) await mobile(ctx, s)
  else await desktop(ctx, s)
  const original = await header.evaluate((el) => {
    const fx = window.fixtureState
    const captured = fx.pressed && el === fx.opener && el.isConnected
    fx.returned = 0
    el.remove()
    return captured
  })
  await activate(button(panel, '收起终端'))
  await panel.waitFor({ state: 'hidden' })
  await until(() => page.evaluate(() => !history.state?.terminalPage))
  check(
    'W23-253',
    original &&
      (await page.evaluate(() => !window.fixtureState.opener.isConnected && !window.fixtureState.returned)) &&
      s.sent.join() === 'open' &&
      !s.frames &&
      !s.closed &&
      (await confirmed(ctx)),
    '显式键盘打开后仅在合成 DOM 移除原入口。收起保留连接，历史退出，未调用断开节点的焦点方法',
  )
}
await probe(run)
