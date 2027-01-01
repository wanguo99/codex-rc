import { check } from './check.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const banner = (p) => p.locator('.interaction-banner-main')
const active = (p, selector) => p.evaluate((s) => document.activeElement.matches(s), selector)
const sent = (p) => p.evaluate(() => window.sends)

export async function keyboard(p, setup, question, approval) {
  const fixed = question('fixed', {
    questions: [
      { id: 'fixed', header: '示例', question: '固定问题', isOther: false, options: [{ label: '乙' }] },
    ],
  })
  for (const [i, how] of ['Enter', 'Space'].entries()) {
    await setup(p, false, [{ ...approval, command: '示例动作', cwd: '/fixture' }])
    await banner(p).press(how)
    await p.locator('.interaction-expanded .request-card').waitFor()
    if (how === 'Space') {
      check(
        'W18-573',
        [
          await active(p, '.option.chosen:enabled'),
          await p.locator('.option.chosen span:nth-child(2)').innerText(),
          await sent(p),
        ],
        [true, '允许本次', []],
      )
    }
    await button(p, '收起交互面板').press(how)
    check(
      ['W18-580', 'W18-581'][i],
      [
        await active(p, '.interaction-banner-main'),
        await p.locator('.interaction-banner .red-dot').count(),
        await sent(p),
      ],
      [true, 1, []],
    )
    await button(p, '查看详情').press(how)
    await p.locator('.request-full-body').waitFor()
    check(
      ['W18-578', 'W18-579'][i],
      [await active(p, 'summary'), await p.locator('details[open] summary').innerText(), await sent(p)],
      [true, '收起详情', []],
    )

    await setup(p, false, [
      question('free', {
        questions: [{ id: 'free', header: '示例', question: '补充问题', isOther: true, options: [] }],
      }),
    ])
    await button(p, '输入').press(how)
    await p.locator('.question input').waitFor()
    check(
      ['W18-574', 'W18-575'][i],
      [await active(p, '.question input'), await p.locator('.question p').innerText(), await sent(p)],
      [true, '补充问题', []],
    )
    await setup(p, false, [fixed])
    await button(p, '查看').press(how)
    await p.locator('.question .option-list').waitFor()
    check(
      ['W18-576', 'W18-577'][i],
      [await active(p, '.question .option-list'), await p.locator('.question p').innerText(), await sent(p)],
      [true, '固定问题', []],
    )
  }

  await setup(p, true, [{ ...approval, command: '示例动作', cwd: '/fixture' }, question()])
  const card = p.locator('.request-card.request-approval')
  const other = p.locator('.question input')
  await other.fill('未提交')
  await card.locator('.option').first().focus()
  await card.locator('summary').click()
  await card.locator('.request-full-body').waitFor()
  const choice = () => p.evaluate(() => window.drafts.get('confirm').choice)
  await button(card, '折叠请求').press('Space')
  await card.locator('.request-full-body').waitFor({ state: 'detached' })
  check(
    'W18-582',
    [
      await card.locator('.request-content').isVisible(),
      await choice(),
      await other.inputValue(),
      await sent(p),
    ],
    [false, 'decline', '未提交', []],
  )
  await button(card, '展开请求').press('Enter')
  check(
    'W18-583',
    [
      await card.locator('summary').innerText(),
      await card.locator('.request-full-body').count(),
      await choice(),
      await other.inputValue(),
      await sent(p),
    ],
    ['查看详情', 0, 'decline', '未提交', []],
  )
}

const rect = (p) =>
  p
    .locator('.interaction-window-stack')
    .evaluate((el) =>
      ['width', 'left', 'bottom', 'max-height'].map((name) =>
        parseFloat(el.style.getPropertyValue('--interaction-' + name)),
      ),
    )
const anchor = new WeakMap()
export async function initial(p) {
  anchor.set(p, await rect(p))
}
export async function held(p) {
  const initial = anchor.get(p)
  const current = await rect(p)
  check('W18-606', [initial[0], current[0], p.viewportSize().width], [560, 560, 390])
  check('W18-607', [current.slice(1), await sent(p)], [initial.slice(1), []])
}
export async function unrelated(p) {
  check('W18-614', [await rect(p), await sent(p)], [anchor.get(p), []])
}
export async function free(p, end) {
  const id = { pointerup: 'W18-611', pointercancel: 'W18-612', blur: 'W18-613' }[end]
  const [width, left] = await rect(p)
  check(id, [width, left, p.viewportSize().width, await sent(p)], [374, 8, 390, []])
}
export async function skipped(p, flags) {
  const [width, left] = await rect(p)
  if (flags.button === 1) {
    check('W18-609', [width, left, p.viewportSize().width, await sent(p)], [374, 8, 390, []])
  } else {
    check('W18-608', [width, left, p.viewportSize().width, await sent(p)], [394, 8, 410, []])
  }
}
export async function typing(p) {
  const [width, left] = await rect(p)
  check(
    'W18-610',
    [width, left, await p.locator('.interaction-answer-in-workspace .question input').count(), await sent(p)],
    [434, 8, 1, []],
  )
}
