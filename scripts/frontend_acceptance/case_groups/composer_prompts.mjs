import { check } from './check.mjs'

const active = (loc) => loc.evaluate((el) => el === document.activeElement)

export async function manager(where, input, option, panel, writes) {
  if (where === 'empty') return
  const id = { archive: 'W15-139', cold: 'W15-140' }[where]
  check(
    id,
    [
      await input.count(),
      await option.getAttribute('aria-disabled'),
      await panel.isVisible(),
      await panel.locator('.template-remove').first().isEnabled(),
      writes,
    ],
    [0, 'true', true, true, []],
  )
}
export async function focused(control, role) {
  check(
    'W15-142',
    [
      await control.evaluate((el, role) => el.classList.contains('template-' + role), role),
      await active(control),
      await control.isEnabled(),
    ],
    [true, true, true],
  )
}
export async function close(method, trigger, input, panel, writes) {
  const id = { close: 'W15-145', Escape: 'W15-146', scrim: 'W15-147' }[method]
  check(
    id,
    [
      await trigger.getAttribute('aria-expanded'),
      await active(trigger),
      await panel.count(),
      await input.inputValue(),
      writes,
    ],
    ['false', true, 0, '', []],
  )
}
export async function add(editor, input) {
  check(
    'W15-155',
    [await editor.inputValue(), await active(editor), await input.inputValue()],
    ['账号收藏', true, '  账号收藏　'],
  )
}
export async function cancel(editor, add, input, state) {
  check(
    'W15-164',
    [await editor.count(), await active(add), await input.inputValue(), state.revision],
    [0, true, '  账号收藏　', 0],
  )
}
export async function edit(editor, input, state) {
  check(
    'W15-158',
    [await editor.inputValue(), await input.inputValue(), state.revision],
    ['正文', '  账号收藏　', 0],
  )
}
export async function newline(editor, input, state) {
  check(
    'W15-159',
    [await editor.inputValue(), await input.inputValue(), state.revision],
    ['正文\n补充', '  账号收藏　', 0],
  )
}
export async function saved(state, choices, editor, add, input, writes) {
  check(
    'W15-165',
    [
      state.revision,
      state.items,
      await choices.allTextContents(),
      await editor.count(),
      await active(add),
      await input.inputValue(),
      writes,
    ],
    [1, ['账号收藏', '正文\n补充'], ['账号收藏', '正文\n补充'], 0, true, '  账号收藏　', []],
  )
}
export async function down(state, choices, writes) {
  check(
    'W15-171',
    [state.revision, state.items, await choices.allTextContents(), writes],
    [2, ['正文\n补充', '账号收藏'], ['正文\n补充', '账号收藏'], []],
  )
}
export async function empty(panel, choices, clear, add, state, writes) {
  check(
    'W15-143',
    [
      await panel.getByText(/暂无常用提示词，点击下方添加/).isVisible(),
      await clear.count(),
      await active(add),
    ],
    [true, 0, true],
  )
  check('W15-169', [state.revision, state.items, await choices.count(), writes], [3, [], 0, []])
}
export async function long(panel, input, editor, save) {
  check(
    'W15-156',
    [
      await panel.getByText(/当前草稿超过 2000 字/).isVisible(),
      (await input.inputValue()).length,
      await editor.inputValue(),
      await save.isDisabled(),
    ],
    [true, 2001, '', true],
  )
}
export async function full(choices, add, state) {
  check('W15-157', [await choices.count(), await add.isDisabled(), state.items.length], [20, true, 20])
}
export async function removed(choices, add, state, workbench, trigger) {
  const rest = Array.from({ length: 20 }, (_, i) => '第' + i + '项').filter((_, i) => i !== 8)
  check(
    'W15-168',
    [await add.isEnabled(), state.revision, state.items, await choices.allTextContents()],
    [true, 1, rest, rest],
  )

  const items = Array.from({ length: 12 }, (_, i) => '提示词 ' + (i + 1))
  items[0] += ' 长文本'.repeat(8)
  await workbench(
    async ({ page, commandWrites }) => {
      await trigger(page).click()
      const list = page.locator('.template-list')
      await list.getByText(items[0], { exact: true }).waitFor()
      const points = [
        ['W15-187', 1440, 1100, 1, false],
        ['W15-188', 1440, 630, 2, false],
        ['W15-189', 1440, 475, 3, false],
        ['W15-192', 1440, 350, 3, true],
        ['W15-192', 390, 640, 1, true],
        ['W15-192', 1440, 1100, 1, false],
      ]
      for (const [id, width, height, columns, overflow] of points) {
        await page.setViewportSize({ width, height })
        await page.waitForFunction(
          ([columns, overflow]) => {
            const list = document.querySelector('.template-list')
            const x = Array.from(
              list.querySelectorAll('.template-choice'),
              (el) => el.getBoundingClientRect().left,
            )
            return new Set(x).size === columns && list.scrollHeight > list.clientHeight === overflow
          },
          [columns, overflow],
        )
        const geometry = await list.evaluate((el) => [
          getComputedStyle(el).getPropertyValue('--cols').trim(),
          el.scrollHeight > el.clientHeight,
          el.scrollWidth <= el.clientWidth,
        ])
        check(
          id,
          [geometry, await list.locator('.template-choice').allTextContents(), commandWrites],
          [[String(columns), overflow, true], items, []],
        )
      }
    },
    {},
    (ctx) => {
      ctx.promptLibraries[0].items = items
    },
  )
}
export function initial(network, data) {
  check('W15-121', [network, data], [['GET'], [['initial'], true, false]])
}
export async function waiting(panel, add, close, started, before) {
  check(
    'W15-124',
    [await panel.getByText('正在读取提示词…').isVisible(), await add.isDisabled(), started - before],
    [true, true, 0],
  )
  check('W15-142', [await close.isEnabled(), await active(close)], [true, true])
}
export async function reload(choices, add, started, before) {
  check(
    'W15-127',
    [await choices.allTextContents(), await add.isEnabled(), started - before],
    [['有效内容'], true, 1],
  )
}
export function write(mode, update, state, calls) {
  if (mode === 'lost') {
    check(
      'W15-128',
      [update.revision, state.revision, update.items, calls],
      [0, 0, ['账号收藏', '新增'], ['PUT']],
    )
  }
}
export async function recovered(calls, state, choices, panel) {
  check(
    'W15-130',
    [calls, state.revision, await choices.allTextContents(), await panel.getByText('已添加。').isVisible()],
    [['PUT', 'GET'], 1, ['账号收藏', '新增'], true],
  )
}
export function reconnected(event, data) {
  const id = { online: 'W15-122', 'codex-rc:read-connection-restored': 'W15-123' }[event]
  check(id, data, [[event], true, false])
}
export function logout(data) {
  check('W15-134', data, [[], false, false])
}
export async function drag(reason, state, ghost, writes) {
  const id = {
    pointerup: 'W15-181',
    pointercancel: 'W15-183',
    lostpointercapture: 'W15-184',
    blur: 'W15-185',
  }[reason]
  const moved = reason === 'pointerup'
  const items = Array.from({ length: 20 }, (_, i) => '项目' + i)
  check(
    id,
    [
      state.revision,
      state.items.indexOf(items[0]) > 0,
      state.items.filter((x) => x !== items[0]),
      await ghost.count(),
      writes,
    ],
    [moved ? 1 : 0, moved, items.slice(1), 0, []],
  )
}
export async function send(key, expected, panel, writes, file, input) {
  const id = { Enter: 'W15-151', Space: 'W15-152' }[key]
  check(
    id,
    [
      writes.map((r) => [r.body.text, r.body.files]),
      await panel.count(),
      await file.isVisible(),
      await input.inputValue(),
    ],
    [[[expected, undefined]], 0, true, '未发送'],
  )
}
export async function cross(panel, state, writes) {
  check('W15-148', [await panel.isVisible(), state.revision, writes], [true, 0, []])
}
export async function resize(initial, before, axis, height, actual, min, max, editor) {
  check(
    'W15-163',
    [
      axis,
      actual > height,
      actual >= min && actual <= max,
      Math.abs(before.width - initial.width) < 1,
      await editor.inputValue(),
    ],
    ['vertical', true, true, true, '可按需扩展'],
  )
}
