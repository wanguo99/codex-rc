import { check } from './check.mjs'

const focused = (locator) => locator.evaluate((el) => el === document.activeElement)
const emitted = (p) => p.evaluate(() => window.calls)
const button = (p, name) => p.getByRole('button', { name, exact: true })
const decisions = async (p) =>
  (await emitted(p)).filter(([event]) => event === 'quickAnswer' || event === 'close' || event === 'answer')

export async function announce(region, title, multi, writes) {
  const state = [
    await region.getAttribute('role'),
    await region.getAttribute('aria-label'),
    await title.getAttribute('aria-live'),
    await title.innerText(),
    await region.locator('.red-dot').getAttribute('aria-hidden'),
    writes.length,
  ]
  if (multi) {
    check('W18-273', state, [
      'region',
      'Codex 提问 · 1/2 · 项目 A · east',
      'polite',
      '项目 A · east',
      'true',
      0,
    ])
  } else {
    check('W18-272', state, ['region', '待处理交互', 'polite', '项目 A · east', 'true', 0])
  }
}

export async function editor(p, state) {
  if (!['ready', 'composing'].includes(state)) return
  const input = p.locator('.composer-editor textarea')
  const active = [
    await input.inputValue(),
    await focused(input),
    await focused(button(p, '同意本次')),
    await emitted(p),
  ]
  if (state === 'ready') {
    check('W18-277', active, ['', false, true, []])
  } else {
    check('W18-279', [await input.getAttribute('data-composing'), active], ['1', ['', true, false, []]])
  }
}

export async function restored(p, outside, event) {
  const state = [
    await focused(outside),
    await outside.inputValue(),
    await p.locator('.interaction-expanded').count(),
    await p.locator('.interaction-banner .red-dot').count(),
    await decisions(p),
  ]
  if (event === 'initial') {
    check('W18-278', state, [true, '有草稿', 0, 1, []])
  } else if (event === 'collapse') {
    check('W18-295', state, [true, '有草稿', 0, 1, []])
  } else {
    check('W18-297', state, [true, '有草稿', 0, 1, []])
  }
}

const folded = new WeakMap()
export async function mobileFold(p, enter, text) {
  folded.set(p, [
    await focused(enter),
    await text.count(),
    await p.locator('.interaction-banner .red-dot').count(),
  ])
}
export async function mobileBack(p, text, windowWrites, commandWrites) {
  check(
    'W18-296',
    [folded.get(p), await text.inputValue(), windowWrites.length, commandWrites.length],
    [[true, 0, 1], '甲的草稿', 0, 0],
  )
  folded.delete(p)
}

export async function status(p) {
  const status = p.locator('.interaction-submit-status[role="status"]')
  check(
    'W18-298',
    [
      await status.innerText(),
      await status.isVisible(),
      await p.locator('.interaction-expanded').count(),
      await decisions(p),
    ],
    ['示例消息', true, 0, []],
  )
}

export async function offers(p, approval, allowed) {
  const texts = await p.locator('.interaction-banner-buttons button').allInnerTexts()
  if (!allowed) {
    check(
      'W18-283',
      [texts, await button(p, '同意本次').count(), await emitted(p)],
      [['查看详情', '拒绝'], 0, []],
    )
  } else if (approval.key === 'synthetic-command') {
    if (approval.options.includes('decline')) {
      check('W18-276', [await focused(button(p, '同意本次')), await emitted(p)], [true, []])
      check('W18-280', [texts, await button(p, '拒绝').isEnabled()], [['查看详情', '拒绝', '同意本次'], true])
    } else {
      check(
        'W18-281',
        [texts, await button(p, '拒绝并中断').isEnabled()],
        [['查看详情', '拒绝并中断', '同意本次'], true],
      )
    }
  }
}
export async function guards(p, prevented) {
  check('W18-284', [prevented[0], await emitted(p)], [true, []])
  check('W18-285', [prevented[1], await emitted(p)], [true, []])
}
export async function incomplete(p) {
  check(
    'W18-282',
    [
      await button(p, '同意本次').isDisabled(),
      await button(p, '拒绝').isEnabled(),
      await p.locator('.interaction-banner-context').innerText(),
      await emitted(p),
    ],
    [true, true, '审批上下文不完整，不能同意。', []],
  )
}
