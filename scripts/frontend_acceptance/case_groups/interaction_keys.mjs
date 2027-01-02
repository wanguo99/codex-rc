import { check } from './check.mjs'

const answers = (p) => p.evaluate(() => window.calls)
const current = (p) =>
  p.evaluate(() => {
    const buttons = Array.from(document.querySelectorAll('.option-list button.option'))
    const key = window.optionKey
    return [
      key ? [key.key, key.shiftKey, key.defaultPrevented] : null,
      buttons.indexOf(document.activeElement),
      buttons.findIndex((b) => b.getAttribute('aria-pressed') === 'true'),
      buttons.filter((b) => b.classList.contains('chosen')).length,
      window.scrollY,
      window.calls,
    ]
  })

export async function observe(p) {
  await p.evaluate(() => {
    document.addEventListener(
      'keydown',
      (e) => {
        if (e.target.closest('.option-list')) window.optionKey = e
      },
      true,
    )
  })
}

export async function moved(p, step) {
  const expected = (key, index, shift = false) => [
    [key, shift, key.startsWith('Arrow')],
    index,
    index,
    1,
    0,
    [],
  ]
  const state = await current(p)
  switch (step) {
    case 'tab':
      check('W18-321', state, expected('Tab', 1))
      break
    case 'back':
      check('W18-322', state, expected('Tab', 0, true))
      break
    case 'focus':
      check('W18-323', state.slice(1), [0, 0, 1, 0, []])
      break
    case 'down':
      check('W18-324', state, expected('ArrowDown', 0))
      break
    case 'up':
      check('W18-325', state, expected('ArrowUp', 1))
      break
    case 'wrapDown':
      check('W18-326', state, expected('ArrowDown', 0))
      break
    case 'wrapUp':
      check('W18-327', state, expected('ArrowUp', 1))
      break
  }
}

async function marks(p) {
  return p
    .locator('.option-list')
    .evaluate((group) => [
      [...group.querySelectorAll('button.option')].map((el) => [
        el.getAttribute('aria-pressed'),
        el.querySelector('.option-indicator').textContent,
        el.querySelector('.keycap')?.textContent,
        el.querySelector('span:nth-child(2)').textContent,
      ]),
      group.querySelector(':scope>small').textContent,
      window.calls,
    ])
}
const hint = '↑ ↓ 选择 · Enter 确认'
export async function decision(p) {
  check('W18-328', await marks(p), [
    [
      ['false', '', undefined, '拒绝'],
      ['true', '›', '↵', '允许本次'],
    ],
    hint,
    [],
  ])
}
export async function candidate(p) {
  check('W18-329', await marks(p), [
    [
      ['true', '›', '↵', '甲第一个'],
      ['false', '', undefined, '乙第二个'],
    ],
    hint,
    [],
  ])
}
export async function answered(p) {
  const list = p.locator('button.option')
  await list.last().focus()
  check('W18-330', await marks(p), [
    [
      ['false', '✓', undefined, '甲第一个'],
      ['true', '›', '↵', '乙第二个'],
    ],
    hint,
    [],
  ])
  await list.first().focus()
}

export async function group(p, key) {
  if (key === 'selected') {
    check('W18-331', await answers(p), [['answer', { choice: 'accept' }]])
  } else if (key === 'empty') {
    check('W18-332', await current(p), [['Enter', false, true], -1, -1, 0, 0, []])
  } else {
    check('W18-333', await current(p), [[' ', false, false], -1, -1, 0, 0, []])
  }
}

export async function guards(p, ignored) {
  const sent = await answers(p)
  check('W18-334', [ignored[2], sent], [true, []])
  check('W18-335', [ignored[5], sent], [true, []])
  check('W18-336', [ignored[0], ignored[3], sent], [true, true, []])
  check('W18-337', [ignored[1], ignored[4], sent], [true, true, []])
}

const clipped = new WeakMap()
async function visible(locator) {
  return locator.evaluate((button) => {
    const area = document.getElementById('app')
    const bounds = area.getBoundingClientRect()
    const box = button.getBoundingClientRect()
    return [
      box.top >= bounds.top - 1 && box.bottom <= bounds.bottom + 1,
      document.activeElement === button,
      window.scrollY,
      window.calls,
    ]
  })
}
export async function clippedBefore(p, locator) {
  clipped.set(p, [await visible(locator)])
}
export async function revealed(p, locator) {
  clipped.get(p).push(await visible(locator))
}
export async function confirmed(p, index) {
  const state = [...clipped.get(p), await answers(p)]
  const expected = [
    [false, true, 0, []],
    [true, true, 0, []],
    [['answer', { answers: { only: ['候选' + index] } }]],
  ]
  if (index === 21) {
    check('W18-338', state, expected)
  } else {
    check('W18-339', state, expected)
  }
  clipped.delete(p)
}
