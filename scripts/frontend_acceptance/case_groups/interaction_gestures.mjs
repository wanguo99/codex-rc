import { check } from './check.mjs'

const panel = (p) => p.locator('.interaction-dock')
const banner = (p) => p.locator('.interaction-banner-main')
const writes = (ctx) => [ctx.windowWrites.length, ctx.commandWrites.length, ctx.interactionWrites.length]
const body = (p) => p.locator('.interaction-stack-preview strong')

export async function next(p, second, windowWrites, commandWrites) {
  const state = [
    await panel(p).locator('.interaction-banner-copy small').innerText(),
    await body(p).allInnerTexts(),
    await banner(p).getAttribute('aria-expanded'),
    windowWrites.length,
    commandWrites.length,
  ]
  if (second) {
    check('W18-873', state, ['选择丁', ['选择甲', '选择乙'], 'false', 0, 0])
  } else {
    check('W18-872', state, ['选择乙', ['选择丙', '选择丁'], 'false', 0, 0])
  }
}
export async function retained(field, windowWrites, commandWrites) {
  check('W18-872', [await field.inputValue(), windowWrites.length, commandWrites.length], ['乙的草稿', 0, 0])
}
export async function previous(field, windowWrites, commandWrites) {
  check('W18-873', [await field.inputValue(), windowWrites.length, commandWrites.length], ['甲的草稿', 0, 0])
}
export async function hidden(p, stack, windowWrites, commandWrites) {
  check(
    'W18-874',
    [
      await stack.getByText('选择乙', { exact: true }).count(),
      await body(p).count(),
      await banner(p).isVisible(),
      windowWrites.length,
      commandWrites.length,
    ],
    [0, 2, true, 0, 0],
  )
}
export async function queued(bubble, cancel, windowWrites, commandWrites) {
  check(
    'W18-875',
    [
      await bubble.getByRole('status', { name: '已排队，等待发送' }).isVisible(),
      await cancel.isVisible(),
      windowWrites.length,
      commandWrites.length,
    ],
    [true, true, 0, 0],
  )
}
export async function cancelled(bubble, cancel, field, windowWrites, commandWrites) {
  check(
    'W18-876',
    [
      await bubble.count(),
      await cancel.count(),
      await field.inputValue(),
      windowWrites.length,
      commandWrites.length,
    ],
    [0, 0, '仅本页待发', 0, 0],
  )
}
export async function folded(p, field, windowWrites, commandWrites) {
  check(
    'W18-877',
    [
      await field.count(),
      await panel(p).getByRole('button', { name: '同意本次' }).isVisible(),
      windowWrites.length,
      commandWrites.length,
    ],
    [0, true, 0, 0],
  )
}

export async function title(p, touch, spot, collapse, interactionWrites) {
  const state = [
    spot.slice(2),
    await collapse.getAttribute('aria-expanded'),
    await panel(p).locator('.request-approval').count(),
    interactionWrites.length,
  ]
  if (touch) {
    check('W18-943', state, [[true, true], 'true', 1, 0])
  } else {
    check('W18-942', state, [[true, true], 'true', 1, 0])
  }
}
export async function wheel(stack, fullyInside, interactionWrites, windowWrites) {
  const scrolled = await stack.evaluate((el) => [
    el.scrollTop > 0,
    el.querySelector('.interaction-banner-actions').scrollTop,
  ])
  check(
    'W18-944',
    [
      scrolled,
      await fullyInside(stack, '.interaction-stack-preview'),
      await stack
        .locator('.interaction-banner-main')
        .getAttribute('aria-label')
        .then((label) => label.includes('合成审批甲')),
      interactionWrites.length,
      windowWrites.length,
    ],
    [[true, 0], [true, true], true, 0, 0],
  )
}
export async function buttons(stack, actions, fullyInside, interactionWrites, windowWrites) {
  const state = await actions.evaluate((el) => [
    el.scrollTop > 0,
    el.lastElementChild.querySelector('button:last-of-type')?.textContent.trim(),
  ])
  check(
    'W18-945',
    [
      state,
      await fullyInside(actions, 'button'),
      await stack.evaluate((el) => el.scrollTop),
      interactionWrites.length,
      windowWrites.length,
    ],
    [[true, '同意本次'], [false, false, true], 0, 0, 0],
  )
}

export async function first(ctx, mobile, full) {
  const p = ctx.page
  const state = [
    await panel(p).getByText('确认第二项', { exact: true }).isVisible(),
    await body(p).count(),
    await full(p).count(),
    writes(ctx),
  ]
  if (mobile) {
    check('W18-948', state, [true, 0, 0, [0, 0, 0]])
  } else {
    check('W18-946', state, [true, 0, 0, [0, 0, 0]])
  }
}
export async function last(ctx, mobile, full) {
  const p = ctx.page
  const state = [
    await banner(p).count(),
    await full(p).count(),
    await p.getByRole('button', { name: '查看待处理交互', exact: true }).isVisible(),
    writes(ctx),
  ]
  if (mobile) {
    check('W18-949', state, [0, 0, true, [0, 0, 0]])
  } else {
    check('W18-947', state, [0, 0, true, [0, 0, 0]])
  }
}
export async function reading(ctx, field, full, enter) {
  const state = [
    await full(ctx.page).count(),
    await field.isVisible(),
    await field.inputValue(),
    await banner(ctx.page).count(),
    writes(ctx),
  ]
  if (enter) {
    check('W18-950', state, [1, true, '待核对的回答', 0, [0, 0, 0]])
  } else {
    check('W18-951', state, [0, true, '待核对的回答', 0, [0, 0, 0]])
  }
}
const afterTap = new WeakMap()
export async function priority(ctx, input, full) {
  afterTap.set(ctx, [await full(ctx.page).count(), await banner(ctx.page).count(), await input.isVisible()])
}
export async function back(ctx, input, full) {
  check(
    'W18-954',
    [
      afterTap.get(ctx),
      await full(ctx.page).count(),
      await input.inputValue(),
      await input.isVisible(),
      writes(ctx),
    ],
    [[1, 0, false], 0, '全屏前草稿', true, [0, 0, 0]],
  )
  afterTap.delete(ctx)
}
