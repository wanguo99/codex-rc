import { check } from './check.mjs'

const visible = (root, selector) => root.locator(selector).isVisible()
const size = (locator) => locator.evaluate((el) => getComputedStyle(el).maxHeight)
const panel = (p) => p.locator('.inline-interaction')

export async function single(p, region, opened, final, writes) {
  const values = [
    await size(region),
    await size(panel(p)),
    await region.locator('details[open]').count(),
    writes.length,
  ]
  if (!opened && !final) {
    check('W18-833', values, ['33%', '320px', 0, 0])
  } else if (opened) {
    check('W18-834', values, ['50%', '300px', 1, 0])
  } else {
    check('W18-834', values, ['33%', '320px', 0, 0])
  }
}

export async function multiple(p, list, cards) {
  const layout = await cards.nth(1).evaluate((card) => {
    const panel = card.closest('.inline-interaction')
    const box = panel.getBoundingClientRect()
    const body = card.closest('.inline-interaction-body')
    return [
      getComputedStyle(panel).containerType,
      getComputedStyle(panel).maxHeight,
      !!card.querySelector('details[open]'),
      card.getBoundingClientRect().height <= body.clientHeight + 1,
      body.clientHeight <= box.height,
      body.scrollHeight > body.clientHeight,
    ]
  })
  check('W18-835', [layout, await list.isVisible()], [['size', '300px', true, true, true, true], true])
}

export async function independent(p, list, top) {
  check(
    'W18-836',
    await list.evaluate(
      (el, previous) => [
        getComputedStyle(el).overflowY,
        el.scrollTop > 0,
        el.scrollHeight > el.clientHeight,
        window.scrollY === previous,
        document.querySelector('.inline-interaction').scrollTop,
      ],
      top,
    ),
    ['auto', true, true, true, 0],
  )
}

export async function captions(p, cards) {
  const first = cards.first(),
    second = cards.nth(1),
    third = cards.nth(2)
  check(
    'W18-837',
    [
      p.viewportSize().width,
      await visible(first, '.request-caption'),
      await visible(first, '.request-heading strong'),
    ],
    [320, false, true],
  )
  check(
    'W18-838',
    [await visible(second, '.request-caption'), await second.locator('.request-caption').innerText()],
    [true, '已提交，等待确认'],
  )
  check(
    'W18-839',
    [await first.locator('.request-origin').count(), await visible(first, '.request-origin')],
    [1, false],
  )
  check(
    'W18-840',
    [await visible(third, '.request-origin'), await third.locator('.request-origin').getAttribute('title')],
    [true, '来源会话：会话 · 环境 · ID: t'],
  )
}

const heading = async (first) => [
  await visible(first, '.request-heading'),
  await visible(first, '.request-heading .interaction-close'),
  await first.locator('summary').evaluate((el) => getComputedStyle(el, '::before').content.includes('审批A')),
]
export async function compressed(first) {
  check('W18-841', await heading(first), [false, false, true])
}
export async function taller(p, first, tick) {
  check('W18-842', await heading(first), [true, true, false])
  await first.locator('summary').click()
  await first.locator('details[open]').waitFor()
  await p.setViewportSize({ width: 810, height: 540 })
  await tick(p)
  check(
    'W18-843',
    [await first.locator('details[open]').count(), await heading(first)],
    [1, [true, true, false]],
  )
}

export async function fallback(focus) {
  check('W18-844', focus, [false, true])
}

const source = '来源会话：样例会话 · 测试设备 · ID: sample-id'
const subtitle = '测试设备 · 样例会话'
const hovering = (locator) => locator.evaluate((el) => [el.matches(':hover'), el.title])
export async function hoverTitle(el, approval) {
  if (approval) {
    check('W18-846', await hovering(el), [true, subtitle])
  } else {
    check('W18-845', await hovering(el), [true, subtitle])
  }
}
export async function hoverSource(el, inline) {
  if (inline) {
    check('W18-848', await hovering(el), [true, source])
  } else {
    check('W18-847', await hovering(el), [true, source])
  }
}
export async function duplicate(origin, subtitleNode) {
  check(
    'W18-849',
    [
      await origin.count(),
      await origin.isHidden(),
      await subtitleNode.isVisible(),
      await subtitleNode.getAttribute('title'),
    ],
    [1, true, true, subtitle],
  )
}
export async function deferred(p, waiting) {
  check(
    'W18-850',
    [await hovering(waiting), await p.evaluate(() => responses.length)],
    [[true, '样例会话'], 0],
  )
}

const initial = new WeakMap()
export async function narrow(p, basis) {
  initial.set(p, [
    await p.locator('#tester').evaluate((el) => el.clientWidth),
    /50% - 3px/.test(await basis()),
  ])
}
export async function wide(p, basis) {
  check(
    'W18-865',
    [initial.get(p), await p.locator('#tester').evaluate((el) => el.clientWidth), /50%/.test(await basis())],
    [[480, true], 481, false],
  )
}
export async function hints(p, touch, hints) {
  const hidden = (await hints()).map((x) => x === 'none')
  check(
    'W18-866',
    [p.viewportSize().height, hidden, await p.locator('.option').isEnabled()],
    [541, [touch, touch], true],
  )
}
export async function low(p, hints) {
  check(
    'W18-867',
    [p.viewportSize().height, await hints(), await p.locator('.option').isEnabled()],
    [540, ['none', 'none'], true],
  )
}
export async function folded(p, read, open) {
  const values = [
    p.viewportSize().height,
    await p.locator('details[open]').count(),
    (await read(p, '.composer-status', 'display')) === 'none',
  ]
  if (open) {
    check('W18-868', values, [400, 1, true])
  } else {
    check('W18-869', values, [400, 0, false])
  }
}
export async function font(p, read, touch) {
  const values = [p.viewportSize().width, await read(p, '.interaction-dock input', 'fontSize')]
  if (touch) {
    check('W18-870', values, [1000, '16px'])
  } else {
    check('W18-871', values, [760, '16px'])
  }
}
