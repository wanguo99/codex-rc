import { check } from './registry_fixture.mjs'
import { attach, confirmed, probe, signal, until } from './terminal_probe.mjs'
async function run(ctx) {
  const { page, panel } = ctx
  const s = await attach(ctx)
  const screen = panel.locator('.xterm-rows')
  const field = panel.locator('.xterm-helper-textarea')
  await page.setViewportSize({ width: 1100, height: 650 })
  await until(() => s.sizes.length > 0)
  await field.focus()
  await signal('marker')
  await until(() => screen.evaluate((el) => el.textContent.trim() === 'AB'))
  const before = await screen.evaluate(
    (el) => !!el.querySelector('.xterm-cursor-blink') && !el.querySelector('[href],a,[role=link]'),
  )
  await signal('lines')
  await until(() => screen.evaluate((el) => el.textContent.includes('TAIL')))
  const rows = await screen.evaluate((el) => el.childElementCount)
  await field.focus()
  await page.keyboard.press('Control+Shift+C')
  const stored = await panel.locator('.copy-output').evaluate((el, n) => {
    const lines = el.value.split('\n')
    return (
      el.readOnly &&
      lines.length === 5000 + n &&
      lines.at(-1) === 'TAIL' &&
      lines.slice(0, -1).every((line) => line === 'R')
    )
  }, rows)
  check(
    'W23-061',
    before &&
      stored &&
      s.sizes.at(-1)[1] === rows &&
      !s.frames &&
      !s.closed &&
      s.sent.join() === 'open' &&
      ctx.streams.length === 1 &&
      (await confirmed(ctx)) &&
      (await page.evaluate(() => !window.fixtureState.reads && !window.fixtureState.writes)),
    '适配行数与发送尺寸一致，闪烁光标标识存在。合成 OSC 52、8 保留可见标记，无链接元素或模拟剪贴板访问。超过容量后只读快照精确保留 5000 行回滚加可见行。只在内存比较，不记录正文',
  )
}
await probe(run)
