import { check } from './check.mjs'

async function colors(notice, inline) {
  return notice.evaluate((el, header) => {
    const example = document.createElement('i')
    example.style.backgroundColor = header ? 'var(--surface-soft)' : 'var(--floating-bg)'
    example.style.color = header ? 'var(--accent)' : 'var(--text)'
    example.style.borderColor = header ? 'var(--border)' : 'var(--dialog-border)'
    el.append(example)
    const expected = getComputedStyle(example),
      actual = getComputedStyle(el)
    const properties = ['color', 'backgroundColor', 'borderTopColor']
    const match = properties.every((key) => actual[key] === expected[key])
    const values = properties.map((key) => actual[key])
    example.remove()
    return [match, actual.position, actual.boxShadow === 'none', values]
  }, inline)
}
export async function header(p, inline) {
  const viewport = p.viewportSize(),
    theme = await p.evaluate(() => document.documentElement.dataset.theme)
  let previous
  try {
    for (const [width, height, mode] of [
      [320, 568, 'dark'],
      [844, 390, 'light'],
    ]) {
      await p.setViewportSize({ width, height })
      await p.evaluate((value) => (document.documentElement.dataset.theme = value), mode)
      await p.waitForFunction((w) => document.querySelector('.list-header')?.offsetWidth === w, width)
      const layout = await inline.evaluate((el) => {
        const box = (selector) => document.querySelector(selector).getBoundingClientRect()
        const rect = el.getBoundingClientRect()
        const spans = [...el.querySelectorAll('span')]
        return [
          spans.map((span) => span.textContent),
          spans.every((span) => getComputedStyle(span).overflowWrap === 'anywhere'),
          el.scrollWidth <= el.clientWidth,
          rect.left >= box('.list-heading h2').right,
          rect.right <= box('.list-header .header-actions').left,
          rect.bottom <= box('.session-filters').top,
        ]
      })
      const narrow = 'W22-212'
      check(narrow, layout, [['服务更新中，', '正在自动重连…'], true, true, true, true, true])
      const [match, position, plain, values] = await colors(inline, true)
      const header = 'W22-220'
      check(
        header,
        [match, position, plain, !previous || values.some((value, i) => value !== previous[i])],
        [true, 'static', true, true],
      )
      previous = values
    }
  } finally {
    await p.setViewportSize(viewport)
    await p.evaluate((value) => {
      if (value) document.documentElement.dataset.theme = value
      else delete document.documentElement.dataset.theme
    }, theme)
  }
}
export async function indicator(notice, state) {
  const details = await notice.evaluate((el) => {
    const style = getComputedStyle(el, '::before')
    return [
      el.dataset.state,
      style.animationName,
      style.animationDuration,
      style.animationIterationCount,
      style.borderRadius,
    ]
  })
  const id = 'W22-221'
  check(id, details, [state, 'scan-spin', '1s', 'infinite', '50%'])
}
export async function chat(workbench, phone) {
  let held = false
  await workbench(
    async ({ page, open, input, controls, commandWrites }) => {
      await open()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      await input.fill('未发送的草稿')
      await page.locator('button.send:enabled').waitFor()
      await page.getByRole('button', { name: /额度 75% · 60%/ }).waitFor()
      await page.evaluate(async () => {
        await document.fonts.ready
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      })
      const before = await input.boundingBox()
      held = controls.interruptRead = true
      controls.eventSocket.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
      const notice = page.locator('.workspace > .service-notice')
      await notice.waitFor()
      const a11y = await notice.evaluate((el) => {
        const r = el.getBoundingClientRect()
        const at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)
        return [
          el.getAttribute('role'),
          el.getAttribute('aria-live'),
          el.getAttribute('aria-atomic'),
          getComputedStyle(el).pointerEvents,
          at !== null && !el.contains(at),
        ]
      })
      const pass = 'W22-134'
      check(
        pass,
        [a11y, await input.evaluate((el) => el === document.activeElement)],
        [['status', 'polite', 'true', 'none', true], true],
      )
      const box = await notice.boundingBox(),
        header = await page.locator('.chat-header').boundingBox()
      const geometry = 'W22-214'
      check(
        geometry,
        [
          box.y >= header.y + header.height,
          box.y + box.height <= before.y,
          await input.boundingBox(),
          await input.inputValue(),
          await page.getByText('项目 A 最近消息', { exact: true }).isVisible(),
          commandWrites,
        ],
        [true, true, before, '未发送的草稿', true, []],
      )
      const views = []
      for (const theme of ['dark', 'light']) {
        await page.evaluate((value) => (document.documentElement.dataset.theme = value), theme)
        const [match, position, plain, values] = await colors(notice, false)
        const floating = 'W22-219'
        check(
          floating,
          [match, position, plain, !views.length || values.some((value, i) => value !== views[0][i])],
          [true, 'absolute', false, true],
        )
        views.push(values)
      }
    },
    { ...phone, holdVersions: () => held },
  )
}
