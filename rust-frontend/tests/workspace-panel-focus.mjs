import assert from 'node:assert/strict'
import axe from 'axe-core'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const focused = (node) => node.evaluate((e) => e === document.activeElement)
const settled = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
function check(ok, result) {
  assert.ok(result, ok)
  console.log(JSON.stringify({ engine, ok }))
}
async function survey(page, axeName) {
  await page.evaluate(axe.source)
  const result = await page.evaluate(async () => {
    const { violations, incomplete, passes } = await window.axe.run(document, {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] },
    })
    return {
      violations: violations.map(({ id, nodes }) => [id, nodes.map((n) => n.target)]),
      incomplete: incomplete.map(({ id, nodes }) => [id, nodes.length]),
      passes: passes.length,
    }
  })
  console.log(JSON.stringify({ engine, axe: axeName, ...result }))
  assert.deepEqual(result.violations, [], axeName)
  assert.ok(result.passes > 0, axeName)
  // axe marks symbol-only buttons as incomplete. Keep that result and also
  // check the label pairing and the arrows' actual opaque foreground/background.
  assert.equal((await button(page, '关闭设置').innerText()).trim(), '×')
  const arrows = await page.locator('.status-preference button:visible').evaluateAll((nodes) =>
    nodes.map((node) => {
      const direction = { '↑': '上移', '↓': '下移' }[node.innerText.trim()]
      const label = node.closest('.status-preference').querySelector('label').innerText.trim()
      const style = getComputedStyle(node)
      const { Color, getContrast } = window.axe.commons.color
      const background = new Color().parseString(style.backgroundColor)
      const foreground = new Color().parseString(style.color)
      return {
        named: !!direction && !!label && node.getAttribute('aria-label') === direction + label,
        solid: background.alpha === 1 && style.opacity === '1' && style.backgroundImage === 'none',
        ratio: getContrast(background, foreground),
      }
    }),
  )
  if (axeName.endsWith('status')) {
    assert.ok(arrows.length > 0 && arrows.every(({ named, solid, ratio }) => named && solid && ratio >= 4.5))
    console.log(
      JSON.stringify({ engine, arrows: arrows.length, minContrast: Math.min(...arrows.map((a) => a.ratio)) }),
    )
  }
}
async function outline(node, expected) {
  const actual = await node.evaluate((e) => {
    const style = getComputedStyle(e)
    return [
      e.matches(':focus-visible'),
      style.outlineStyle,
      style.outlineColor,
      parseFloat(style.outlineWidth) >= 2,
    ]
  })
  assert.deepEqual(actual, [true, 'solid', expected, true])
}
async function theme(page, scheme) {
  await page.emulateMedia({ colorScheme: scheme })
  await page.waitForFunction((value) => document.documentElement.dataset.theme === value, scheme)
  await settled(page)
  const values = await page.evaluate(() => [
    getComputedStyle(document.documentElement).backgroundColor,
    getComputedStyle(document.body).backgroundColor,
    document.querySelector('meta[name=theme-color]').content,
    document.querySelector('meta[name=color-scheme]').content,
  ])
  const light = scheme === 'light'
  const color = light ? 'rgb(245, 251, 255)' : 'rgb(3, 10, 17)'
  assert.deepEqual(values, [color, color, light ? '#f5fbff' : '#030a11', scheme])
  console.log(JSON.stringify({ engine, ok: light ? 'W24-213' : 'W24-214', ...page.viewportSize() }))
}
async function visibleControl(node, minWidth, minHeight) {
  assert.ok(
    await node.evaluate(
      (e, [w, h]) => {
        const r = e.getBoundingClientRect()
        return (
          r.width >= w &&
          r.height >= h &&
          r.x >= 0 &&
          r.y >= 0 &&
          r.right <= innerWidth &&
          r.bottom <= innerHeight &&
          e.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2))
        )
      },
      [minWidth, minHeight],
    ),
  )
}
async function mobile(panel, portrait) {
  const close = button(panel, '关闭设置'),
    save = button(panel, '保存设置')
  assert.equal(await panel.getAttribute('aria-modal'), 'true')
  const values = await panel.evaluate((e) => ({
    viewport: document.querySelector('meta[name=viewport]').content,
    coarse: matchMedia('(pointer:coarse) and (hover:none)').matches,
    size: ['input[type=number]', 'select[aria-label=主题]'].map(
      (selector) => getComputedStyle(e.querySelector(selector)).fontSize,
    ),
    clipped: document.documentElement.scrollWidth > innerWidth || e.scrollWidth > e.clientWidth,
  }))
  assert.doesNotMatch(values.viewport, /user-scalable\s*=\s*(?:no|0)|maximum-scale/i)
  assert.deepEqual(values.size, ['16px', '16px'])
  check(portrait ? 'W24-209' : 'W24-210', values.coarse && !values.clipped)
  const min = portrait ? 36 : 34
  await visibleControl(close, min, min)
  await visibleControl(save, 44, portrait ? 44 : 34)
  check(portrait ? 'W24-211' : 'W24-212', (await close.boundingBox()).width === min)
}
async function scrollSeparately(page, panel) {
  const tabs = panel.getByRole('tablist', { name: '系统设置分类' })
  const fields = panel.getByRole('tabpanel', { name: '状态' })
  const save = button(panel, '保存设置')
  const top = (el) => el.evaluate((e) => e.scrollTop)
  const footer = await save.boundingBox()
  async function wheel(el, down) {
    await el.hover()
    await page.mouse.wheel(0, down ? 650 : -650)
    await page.waitForFunction(
      ([e, end]) =>
        end ? e.scrollTop > 0 && e.scrollTop + e.clientHeight >= e.scrollHeight - 1 : e.scrollTop === 0,
      [await el.elementHandle(), down],
    )
    await settled(page)
    assert.deepEqual(await save.boundingBox(), footer)
    assert.deepEqual(await page.evaluate(() => [scrollX, scrollY]), [0, 0])
  }
  await wheel(tabs, true)
  check('W24-782', (await top(fields)) === 0)
  const offset = await top(tabs)
  await wheel(fields, true)
  assert.equal(await fields.evaluate((e) => getComputedStyle(e).overscrollBehaviorY), 'contain')
  check('W24-783', (await top(tabs)) === offset)
  await survey(page, '844x300-dark-status')
  const content = await top(fields)
  await wheel(tabs, false)
  assert.equal(await top(fields), content)
  await wheel(fields, false)
  assert.equal(await top(tabs), 0)
}
async function test(ctx) {
  const { page, api, writes } = ctx
  const errors = []
  page.on('pageerror', (e) => errors.push(e.name))
  ctx.updateAttention(false, undefined, false)
  await loginWorkspace(ctx)
  const select = page.locator('.rail-footer .rail-theme-picker select')
  if ((await select.inputValue()) !== 'system') {
    const put = page.waitForResponse(
      (r) => new URL(r.url()).pathname === api + '/appearance' && r.request().method() === 'PUT',
    )
    await select.selectOption('system')
    assert.ok((await put).ok())
  }
  const puts = () => writes.filter((p) => p === api + '/appearance').length
  const saved = puts()
  const opener = button(page, '展开导航侧栏')
  const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
  const close = button(panel, '关闭设置'),
    save = button(panel, '保存设置')
  const tab = (name) => panel.getByRole('tab', { name, exact: true })
  const field = panel.getByLabel('正文宽度百分比', { exact: true })
  const slider = panel.getByRole('slider', { name: '桌面正文宽度' })
  await page.setViewportSize({ width: 390, height: 820 })
  await theme(page, 'light')
  await opener.press('Enter')
  const settings = button(page.getByRole('dialog', { name: '导航侧栏' }), '系统设置')
  await settings.press('Tab')
  await page.keyboard.press('Shift+Tab')
  await outline(settings, 'rgb(27, 89, 104)')
  await page.keyboard.press('Enter')
  await save.waitFor()
  await settled(page)
  check('W24-187', await focused(close))
  await outline(close, 'rgb(39, 139, 153)')
  await mobile(panel, true)
  await page.keyboard.press('Shift+Tab')
  check('W24-020', await focused(save))
  await page.keyboard.press('Tab')
  check('W24-019', await focused(close))
  await page.keyboard.press('Tab')
  check('W24-188', await focused(tab('外观')))
  await page.keyboard.press('Shift+Tab')
  check('W24-189', await focused(close))

  const width = Number(await slider.inputValue())
  await slider.press('ArrowLeft')
  check('W24-044', Number(await field.inputValue()) === width - 1)
  await slider.press('ArrowRight')
  check('W24-045', Number(await field.inputValue()) === width)
  await slider.press('ArrowLeft')
  await page.setViewportSize({ width: 320, height: 568 })
  await theme(page, 'dark')
  await outline(slider, 'rgb(62, 244, 255)')
  assert.ok(await focused(slider))
  assert.equal(await field.inputValue(), String(width - 1))
  await visibleControl(close, 36, 36)
  await visibleControl(save, 44, 44)
  await survey(page, '320x568-dark-appearance')
  await page.setViewportSize({ width: 844, height: 390 })
  await theme(page, 'light')
  await mobile(panel, false)
  assert.equal(await field.inputValue(), String(width - 1))

  await tab('状态').press('Space')
  await settled(page)
  const selected = tab('状态')
  assert.equal(await panel.getByRole('tab', { selected: true }).count(), 1)
  assert.equal(await panel.getByRole('tab').and(panel.locator('[tabindex="0"]')).count(), 1)
  check(
    'W24-208',
    await selected.evaluate((e) => {
      const pane = document.getElementById(e.getAttribute('aria-controls'))
      return (
        e.tabIndex === 0 &&
        e.getAttribute('aria-selected') === 'true' &&
        pane.getAttribute('aria-labelledby') === e.id &&
        pane.getClientRects().length > 0
      )
    }),
  )
  await page.setViewportSize({ width: 844, height: 300 })
  await theme(page, 'dark')
  await scrollSeparately(page, panel)
  await selected.press('ArrowUp')
  assert.ok(await focused(tab('终端')))
  await page.keyboard.press('Home')
  assert.ok(await focused(tab('外观')))
  await page.setViewportSize({ width: 1024, height: 768 })
  await theme(page, 'light')
  assert.equal(await panel.getAttribute('aria-modal'), null)
  await survey(page, '1024x768-light-appearance')
  assert.equal(await field.inputValue(), String(width - 1))
  assert.equal(await panel.getByLabel('主题', { exact: true }).inputValue(), 'system')

  await page.setViewportSize({ width: 390, height: 820 })
  await theme(page, 'dark')
  await close.press('Escape')
  await panel.waitFor({ state: 'detached' })
  await settled(page)
  assert.ok(await focused(opener))
  const originalOpener = await opener.elementHandle()
  await opener.press('Enter')
  await settings.press('Tab')
  await page.keyboard.press('Shift+Tab')
  await outline(settings, 'rgb(62, 244, 255)')
  check('W24-205', await focused(settings))
  await page.keyboard.press('Escape')
  await page.getByRole('dialog', { name: '导航侧栏' }).waitFor({ state: 'detached' })
  await settled(page)
  check('W24-191', await originalOpener.evaluate((e) => e.isConnected && e === document.activeElement))
  assert.equal(puts(), saved)
  assert.deepEqual(errors, [])
}
await withWorkspaceFixture(test, { hasTouch: true, terminal: true })
