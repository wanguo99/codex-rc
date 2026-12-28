import { check } from './check.mjs'

export async function tabs(dialog, n, touch) {
  const [desktop, mobile, labels] = {
    外观: ['W24-021', 'W24-027', ['主题', '桌面正文宽度']],
    交互: ['W24-022', 'W24-028', ['待处理交互', '跨设备同步阅读进度']],
    终端: ['W24-023', 'W24-029', ['系统粘贴前提示', '粘贴后自动回车']],
    状态: ['W24-024', 'W24-030', ['模型', '上下文']],
    通知: ['W24-025', 'W24-031', ['通知类型']],
    更新: ['W24-026', 'W24-032', ['当前版本', '反馈']],
  }[n]
  const panel = dialog.getByRole('tabpanel')
  const chosen = dialog.getByRole('tab', { selected: true })
  const active = await dialog.locator('[role=tab][tabindex="0"]').allTextContents()
  const text = await panel.innerText()
  const id = touch ? mobile : desktop
  check(
    id,
    [
      active.map((s) => s.trim()),
      await dialog.getByRole('tablist').getAttribute('aria-orientation'),
      await chosen.getAttribute('aria-controls'),
      await panel.getAttribute('aria-labelledby'),
      labels.every((s) => text.includes(s)),
    ],
    [[n], 'vertical', await panel.getAttribute('id'), await chosen.getAttribute('id'), true],
  )
  if (n === '更新') {
    const hidden = 'W24-099'
    check(hidden, await dialog.getByRole('button', { name: /^(恢复默认|保存设置)$/ }).count(), 0)
  }
}

export async function reverse(dialog) {
  const id = 'W24-020'
  check(
    id,
    await dialog.evaluate(
      (el) =>
        [...el.querySelectorAll('button,input,select,textarea,a[href],[tabindex="0"]')]
          .filter(
            (a) =>
              a.tabIndex >= 0 &&
              !a.matches(':disabled') &&
              a.getClientRects().length &&
              !a.closest('[inert]'),
          )
          .at(-1) === document.activeElement,
    ),
    true,
  )
}
export async function forward(close) {
  const id = 'W24-019'
  check(
    id,
    await close.evaluate((el) => [document.activeElement === el, el.tabIndex, el.matches(':enabled')]),
    [true, 0, true],
  )
}
export async function closed(dialog, p) {
  const id = 'W24-015'
  check(
    id,
    [
      await dialog.isVisible(),
      await p.getByRole('button', { name: '展开导航侧栏' }).evaluate((el) => document.activeElement === el),
    ],
    [false, true],
  )
}

export async function rail(p, picker, theme, data, touch) {
  const [desktop, mobile, title, revision] = {
    dark: ['W24-004', 'W24-007', '深色模式', 1],
    light: ['W24-005', 'W24-008', '浅色模式', 0],
    system: ['W24-006', 'W24-009', '跟随系统', 2],
  }[theme]
  const resolved =
    theme === 'system'
      ? await p.evaluate(() => (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'))
      : theme
  const root = p.locator('.rail-theme-picker')
  const icon = resolved === 'light' ? '.rail-theme-sun' : '.rail-theme-moon'
  const id = touch ? mobile : desktop
  check(
    id,
    [
      data.revision,
      data.settings.theme,
      await picker.inputValue(),
      await root.getAttribute('title'),
      await root.locator(icon).isVisible(),
      ...(touch
        ? [
            await root.locator('.rail-label').innerText(),
            await root.locator('.rail-theme-chevron').isVisible(),
          ]
        : []),
    ],
    [revision, theme, theme, title, true, ...(touch ? [title, true] : [])],
  )
  const stored = 'W24-123'
  check(stored, await p.evaluate(() => [history.state.codexRcThemePreference, !!history.state.rcDevice]), [
    theme,
    true,
  ])
}

export async function scheme(p, mode) {
  const [id, border, hex, rgb] =
    mode === 'dark'
      ? ['W24-120', 'W24-214', '#030a11', 'rgb(3, 10, 17)']
      : ['W24-121', 'W24-213', '#f5fbff', 'rgb(245, 251, 255)']
  const [theme, pref, scheme, chrome, background, variable] = await p.evaluate(() => {
    const root = document.documentElement,
      style = getComputedStyle(root)
    return [
      root.dataset.theme,
      history.state.codexRcThemePreference,
      document.querySelector('meta[name=color-scheme]').content,
      document.querySelector('meta[name=theme-color]').content,
      style.backgroundColor,
      style.getPropertyValue('--browser-chrome').trim(),
    ]
  })
  check(id, [theme, pref], [mode, 'system'])
  check(border, [chrome, background, variable], [hex, rgb, hex])
  const metadata = 'W24-122'
  check(metadata, [theme, scheme, chrome], [mode, mode, hex])
}

export async function noTerminal(dialog) {
  const id = 'W24-037'
  check(
    id,
    [
      (await dialog.getByRole('tab').allTextContents()).map((x) => x.trim()),
      await dialog.locator('[role=tabpanel][id$="终端"]').count(),
    ],
    [['外观', '交互', '状态', '通知', '更新'], 0],
  )
}
export async function drag(p, range, width, personal) {
  const id = 'W24-041'
  const { x, y, width: w, height: h } = await range.boundingBox()
  await p.mouse.move(x + w / 2, y + h / 2)
  await p.mouse.down()
  await p.mouse.move(x + w - 2, y + h / 2, { steps: 4 })
  await p.mouse.up()
  check(id, [await range.inputValue(), await width.inputValue(), personal.revision], ['100', '100', 0])
  await width.fill('76')
}
export async function step(key, width, range) {
  const [id, value] = {
    Home: ['W24-042', '50'],
    End: ['W24-043', '100'],
    ArrowLeft: ['W24-044', '99'],
    ArrowRight: ['W24-045', '51'],
  }[key]
  check(id, [await range.inputValue(), await width.inputValue()], [value, value])
}
export async function discard(dialog, personal) {
  const id = 'W24-014'
  check(id, [await dialog.isVisible(), personal.revision, personal.settings], [false, 0, null])
}
export async function saved(p, body, value, theme, personal) {
  const id = { system: 'W24-038', light: 'W24-039', dark: 'W24-040' }[value]
  check(
    id,
    [
      body.theme,
      personal.settings.theme,
      await theme.inputValue(),
      await p.evaluate(() => history.state.codexRcThemePreference),
    ],
    [value, value, value, value],
  )
}

export async function remove(muted, personal) {
  const id = 'W24-052'
  check(
    id,
    [
      await muted.getByRole('button', { name: '取消勿扰' }).count(),
      (await muted.innerText()).includes('项目 A'),
      personal.settings.mutedSessions.length,
    ],
    [1, true, 2],
  )
}
export function switches(body, state, personal) {
  const server = personal.settings
  const muted = 'W24-052'
  check(
    muted,
    [body.mutedSessions, server.mutedSessions],
    Array(2).fill([{ target: 'east', threadId: 'shared' }]),
  )
  const render = state ? 'W24-056' : 'W24-055'
  check(render, [body.renderAllMessages, server.renderAllMessages], [!state, !state])
  const enter = state ? 'W24-059' : 'W24-060'
  check(enter, [body.terminalPasteEnter, server.terminalPasteEnter], [state, state])
  if (state) {
    const popup = 'W24-048'
    check(
      popup,
      [body.autoInteractionPopup, server.autoInteractionPopup, server.mutedSessions.length],
      [true, true, 1],
    )
    const paste = 'W24-057'
    check(paste, [body.confirmSystemPaste, server.confirmSystemPaste], [true, true])
  } else {
    const reading = 'W24-054'
    check(reading, [body.syncReading, server.syncReading], [false, false])
  }
}
