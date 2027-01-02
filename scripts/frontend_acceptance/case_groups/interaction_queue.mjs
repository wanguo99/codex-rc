import { check } from './check.mjs'

const previews = (p) => p.locator('.interaction-stack-preview')
const front = (p) => p.locator('.interaction-dock')
const stack = (p) => p.locator('.interaction-window-stack')
const banner = (p) => p.locator('.interaction-banner-main')
const focused = (locator) => locator.evaluate((el) => el === document.activeElement)
const button = (p, name) => p.getByRole('button', { name, exact: true })
const counts = (p) => p.evaluate(() => [window.fixture.reads, window.sends.length])
const titles = (p) => previews(p).locator('strong').allTextContents()

export async function waiting(p) {
  check(
    'W18-540',
    [await counts(p), await stack(p).count(), await p.evaluate(() => window.unlock.length)],
    [[1, 0], 0, 1],
  )
}
export async function delta(p, setup, question, approval, index, visibility, tick) {
  await setup(p, false, [question('first')])
  const text = (name) => front(p).getByText('请回答' + name, { exact: true })
  await text('first').waitFor()
  check(
    'W18-546',
    [await front(p).count(), await previews(p).count(), await front(p).getAttribute('aria-label')],
    [1, 0, '待处理交互'],
  )
  await index(p, [question('first'), question('next'), approval])
  await previews(p).nth(1).waitFor()
  check(
    'W18-541',
    [await counts(p), await text('first').isVisible(), await titles(p)],
    [[2, 0], true, ['请回答next', '模拟审批']],
  )
  check(
    'W18-551',
    [await previews(p).last().getAttribute('aria-label'), await titles(p)],
    ['显示 模拟审批 · 示例 · 测试设备', ['请回答next', '模拟审批']],
  )
  await banner(p).click()
  await p.locator('.interaction-expanded').waitFor()
  await index(p, [question('next')])
  await text('next').waitFor()
  check(
    'W18-549',
    [
      await banner(p).isVisible(),
      await p.locator('.interaction-expanded').count(),
      await previews(p).count(),
      await counts(p),
    ],
    [true, 0, 0, [3, 0]],
  )

  await visibility(p, 'hidden')
  await setup(p, false, [question('later')])
  await tick(p)
  const before = [await counts(p), await stack(p).count()]
  await visibility(p, 'visible')
  await text('later').waitFor()
  check('W18-542', [before, await counts(p), await titles(p)], [[[0, 0], 0], [1, 0], []])

  await setup(p, false, [question('first'), question('retry')], { reject: true })
  await banner(p).click()
  const field = p.getByPlaceholder('输入其他操作或答案')
  await field.fill('草稿')
  await field.press('Enter')
  await p
    .getByText(/提交未完成/)
    .first()
    .waitFor()
  check(
    'W18-553',
    [await previews(p).first().getAttribute('aria-label'), await counts(p)],
    ['显示 提交未完成 · 请回答first · 示例 · 测试设备', [2, 1]],
  )
}

export async function suppress(p, modal) {
  const state = [
    await p.locator(modal ? '.modal-scrim' : '.rail-drawer').isVisible(),
    await counts(p),
    await stack(p).count(),
  ]
  if (modal) {
    check('W18-543', state, [true, [0, 0], 0])
  } else {
    check('W18-544', state, [true, [0, 0], 0])
  }
}

export async function overlays(workbench, fromProject) {
  const { presentQuestions } = await fromProject('tests/workspace/question-cards.mjs')
  await workbench(async (ctx) => {
    const { page: p, windowWrites } = ctx
    presentQuestions(ctx, [{ id: 'overlay', header: '示例', question: '遮罩后待办', isOther: true }], false)
    await banner(p).waitFor()
    const inert = async () => {
      await p.waitForFunction(() => !!document.querySelector('.interaction-window-stack')?.closest('[inert]'))
      return [
        await banner(p).evaluate((el) => {
          el.focus()
          return document.activeElement === el
        }),
        await stack(p).count(),
        windowWrites.length,
      ]
    }
    const released = () =>
      p.waitForFunction(() => {
        const el = document.querySelector('.interaction-window-stack')
        return !!el && !el.closest('[inert]')
      })
    await button(p.getByLabel('工作台工具', { exact: true }), '系统设置').click()
    const settings = p.getByRole('dialog', { name: '系统设置', exact: true })
    await settings.waitFor()
    check('W18-545', await inert(), [false, 1, 0])
    await button(settings, '关闭设置').click()
    await released()
    await button(p, '新建会话').click()
    await button(p, '关闭新建会话').waitFor()
    check('W18-543', await inert(), [false, 1, 0])
    await button(p, '关闭新建会话').click()
    await released()
    await p.setViewportSize({ width: 390, height: 720 })
    await button(p, '展开导航侧栏').click()
    await p.getByRole('dialog', { name: '导航侧栏' }).waitFor()
    check('W18-544', await inert(), [false, 1, 0])
  })
}

export async function queue(p) {
  check(
    'W18-547',
    [
      await front(p).getAttribute('aria-label'),
      await titles(p),
      await previews(p).evaluateAll((items) => items.map((i) => i.ariaLabel)),
    ],
    [
      '模拟问题 · 示例 · 测试设备',
      ['请回答B', '请回答C'],
      ['显示 请回答B · 示例 · 测试设备', '显示 请回答C · 示例 · 测试设备'],
    ],
  )
  check(
    'W18-548',
    [await previews(p).count(), await p.locator('.interaction-stack-more').allInnerTexts()],
    [2, ['另有 2 项']],
  )
  check('W18-550', await previews(p).first().locator('strong').innerText(), '请回答B')
}

export async function status(p) {
  check(
    'W18-552',
    await previews(p).first().getAttribute('aria-label'),
    '显示 结果待核对 · 请回答unknown · 示例 · 测试设备',
  )
  check(
    'W18-554',
    await previews(p).last().getAttribute('aria-label'),
    '显示 已提交，等待确认 · 示例 · 测试设备',
  )
}

export async function manual(p) {
  check(
    'W18-565',
    [
      await focused(banner(p)),
      await titles(p),
      await front(p).getByText('请回答A', { exact: true }).isVisible(),
      await p.evaluate(() => window.sends),
    ],
    [true, ['请回答B', '请回答C'], true, []],
  )
}
export async function placeholder(p) {
  check(
    'W18-566',
    [
      await focused(banner(p)),
      await front(p)
        .getByText(/正在核对请求/)
        .count(),
      await front(p).locator('.request-card').count(),
      await counts(p),
    ],
    [true, 1, 0, [1, 0]],
  )
}
export async function elsewhere(p, destination) {
  check(
    'W18-567',
    [await focused(destination), await button(p, '输入').isVisible(), await p.evaluate(() => window.sends)],
    [true, true, []],
  )
}
export async function hidden(p, question, index, tick) {
  check(
    'W18-568',
    [
      await stack(p).count(),
      await p.evaluate(() => [window.fixture.pending.map((q) => q.key), window.sends]),
    ],
    [0, [['alpha'], []]],
  )
  // The manual open can queue a second read after the automatic one.
  await p.evaluate(() => {
    window.fixture.pause = false
    window.unlock.splice(0).forEach((done) => done())
  })
  await tick(p)
  await index(p, [question()])
  await tick(p)
  check(
    'W18-569',
    [
      await stack(p).count(),
      await p.evaluate(() => [
        window.props.sources[0].keys,
        window.fixture.pending.map((q) => q.key),
        window.sends,
      ]),
    ],
    [0, [['alpha'], ['alpha'], []]],
  )
}
export async function evicted(p) {
  check(
    'W18-570',
    [
      await stack(p).getByText('题目r0', { exact: true }).isVisible(),
      await stack(p).getByText('题目r8192', { exact: true }).count(),
      await previews(p).count(),
    ],
    [true, 0, 0],
  )
}
