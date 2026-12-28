import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const focus = (p, selector) => p.evaluate((s) => document.activeElement.matches(s), selector)
const calls = (p) => p.evaluate(() => window.calls)

async function panel(p, request) {
  await p.evaluate(async (quickRequest) => {
    const { default: Card } = await import('/src/features/interactions/PendingCard.vue')
    await window.mount(
      'features/interactions/InteractionPanel.vue',
      {
        title: '待处理交互',
        subtitle: '设备 · 会话',
        dock: true,
        quickRequest,
      },
      {
        default: ({ openDetails }) =>
          Vue.h(Card, {
            request: quickRequest,
            sourceEnvironment: '设备',
            sourceSession: '会话',
            disabled: false,
            openDetails,
            onAnswer: () => window.calls.push(['answer']),
          }),
      },
      ['close', 'quickAnswer', 'panelMode'],
    )
  }, request)
}

async function heading(p) {
  return [
    await p.locator('.dialog-header h2').innerText(),
    await p.locator('.dialog-header p').getAttribute('title'),
    await p.locator('.dialog-footer small').textContent(),
    await calls(p),
  ]
}
const help = '仅手动操作才会提交响应 · 面板内 Esc 收起'
const preview = (p) => p.locator('.interaction-banner-copy small')
async function described(p) {
  const main = p.locator('.interaction-banner-main')
  const key = await main.getAttribute('aria-describedby')
  return [
    await main.innerText(),
    await preview(p).textContent(),
    !!key && key === (await p.locator('.interaction-banner-copy').getAttribute('id')),
    await p.locator('.request-card').count(),
    await calls(p),
  ]
}

export async function expand(t, component, kinds) {
  const p = await component(t, { hasTouch: true, viewport: { width: 430, height: 850 } })
  const banner = p.locator('.interaction-banner-main')
  const approval = [['panelMode', 'approval']]
  for (const request of [kinds[0], kinds[6]]) {
    for (const how of ['click', 'Enter']) {
      await panel(p, request)
      if (how === 'click') await banner.click()
      else await banner.press('Enter')
      await p.locator('.interaction-expanded .request-card').waitFor()
      const mcp = request.approvalKind === 'mcpTool'
      const selected = await p.locator('.option.chosen span:nth-child(2)').allTextContents()
      const target = mcp ? '.option-list' : '.option.chosen:enabled'
      const state = [await focus(p, target), selected, await calls(p)]
      const expected = [true, mcp ? [] : ['允许本次'], approval]
      if (how === 'click') {
        check('W18-286', state, expected)
      } else {
        check('W18-287', state, expected)
      }
      if (!mcp) {
        check('W18-292', await heading(p), [request.title, '设备 · 会话', help, approval])
      }
    }
  }
  await panel(p, kinds[0])
  await button(p, '查看详情').click()
  await p.locator('.request-approval-details[open] .request-full-body').waitFor()
  check(
    'W18-291',
    [
      await focus(p, '.request-approval-details summary'),
      await p.getByLabel('命令完整内容').textContent(),
      await calls(p),
    ],
    [true, kinds[0].command, approval],
  )

  const base = {
    key: 'question',
    method: 'item/tool/requestUserInput',
    title: '提问',
    options: [],
    submitted: false,
    contextVersion: 'b'.repeat(64),
  }
  const free = {
    ...base,
    questions: [
      { id: 'free', header: '题目', question: '首 \n问' + '🌱'.repeat(90), isOther: true, options: [] },
    ],
  }
  const answer = [['panelMode', 'answer']]
  for (const touch of [false, true]) {
    await panel(p, free)
    check('W18-274', await described(p), ['输入', '首 问' + '🌱'.repeat(81) + '…', true, 0, []])
    if (touch) {
      const box = await preview(p).boundingBox()
      await p.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2)
    } else await button(p, '输入').click()
    const input = p.locator('.question input')
    await input.waitFor()
    const state = [await focus(p, '.question input'), await input.inputValue(), await calls(p)]
    if (touch) {
      check('W18-289', state, [true, '', answer])
    } else {
      check('W18-288', state, [true, '', answer])
    }
    check('W18-293', await heading(p), ['待处理交互', '设备 · 会话', help, answer])
  }
  const fixed = {
    ...base,
    questions: [
      {
        id: 'fixed',
        header: '题目',
        question: '固定' + ' '.repeat(254) + '截断',
        isOther: false,
        options: [{ label: '甲' }, { label: '乙' }],
      },
    ],
  }
  await panel(p, fixed)
  check('W18-275', await described(p), ['查看', '固定…', true, 0, []])
  await button(p, '查看').click()
  await p.locator('.question .option-list').waitFor()
  check(
    'W18-290',
    [
      await focus(p, '.question .option-list'),
      await p.locator('.question .option').count(),
      await p.locator('.question input').count(),
      await calls(p),
    ],
    [true, 2, 0, []],
  )
  check('W18-294', await heading(p), ['待处理交互', '设备 · 会话', help, []])
}

export async function collapse(p, request, how, tick) {
  const key = how === 'Enter'
  await p.evaluate(async (request) => {
    const { default: Card } = await import('/src/features/interactions/PendingCard.vue')
    const cards = ['第一', '第二'].map((name, index) => ({
      ...request,
      title: name + '审批',
      key: 'sample-' + index,
      command: '内容' + index,
    }))
    window.visibleCount = Vue.ref(2)
    await window.mount(
      'features/interactions/InteractionPanel.vue',
      { dock: false, title: '审批', subtitle: '设备' },
      {
        default: () =>
          cards.slice(0, window.visibleCount.value).map((request) =>
            Vue.h(Card, {
              key: request.key,
              request,
              total: window.visibleCount.value,
              sourceEnvironment: '设备',
              sourceSession: '会话',
              disabled: false,
              onAnswer: () => window.calls.push(['answer']),
            }),
          ),
      },
    )
  }, request)
  const cards = p.locator('.request-card')
  const first = cards.first()
  const summary = first.locator('summary')
  await summary.click()
  await first.getByLabel('命令完整内容').waitFor()
  const collapse = button(first, '折叠请求')
  if (key) await collapse.press('Enter')
  else await collapse.click()
  await first.locator('.request-full-body').waitFor({ state: 'detached' })
  const expand = button(first, '展开请求')
  const folded = [
    await first.locator('.request-content').isVisible(),
    await expand.getAttribute('aria-expanded'),
    await first.locator('.request-heading strong').innerText(),
    await first.locator('.request-origin').getAttribute('title'),
    await cards.nth(1).locator('.request-content').isVisible(),
    await cards.nth(1).locator('.request-heading strong').innerText(),
    await calls(p),
  ]
  const expected = [false, 'false', '第一审批', '来源会话：会话 · 设备', true, '第二审批', []]
  if (key) {
    check('W18-316', folded, expected)
  } else {
    check('W18-315', folded, expected)
  }
  await p.evaluate(() => {
    window.visibleCount.value = 1
  })
  await tick(p)
  const retained = [await cards.count(), await expand.isVisible()]
  if (key) await expand.press('Space')
  else await expand.click()
  await summary.waitFor()
  const opened = [
    retained,
    await summary.innerText(),
    await first.locator('.request-full-body').count(),
    await collapse.count(),
    await expand.count(),
    await calls(p),
  ]
  if (key) {
    check('W18-318', opened, [[1, true], '查看详情', 0, 0, 0, []])
  } else {
    check('W18-317', opened, [[1, true], '查看详情', 0, 0, 0, []])
  }
}

const listeners = new WeakMap()
export async function opened(p, observed) {
  const state = await p.evaluate(() => {
    const { target, card } = window.followers[0]
    const a = card.getBoundingClientRect(),
      b = target.getBoundingClientRect()
    return [
      target.contains(card),
      !!card.querySelector('details[open]'),
      Math.abs(a.top - b.top) <= 2 || (a.top >= b.top && a.bottom <= b.bottom),
      window.toggles,
    ]
  })
  check('W18-319', [await observed(), state], [[[1, false]], [true, true, true, [[false, true]]]])
}
export async function resized(p, observed, top) {
  listeners.set(p, [
    await observed(),
    await p.evaluate((top) => {
      const { target, card } = window.followers.at(-1)
      return [
        target.scrollTop > 0,
        Math.abs(card.getBoundingClientRect().top - target.getBoundingClientRect().top) < 2,
        window.scrollY === top,
      ]
    }, top),
  ])
}
export async function unloaded(p) {
  const stopped = await p.evaluate(() => window.followers.map((row) => row.stopped))
  check(
    'W18-320',
    [listeners.get(p), stopped],
    [
      [
        [
          [1, true],
          [3, false],
        ],
        [true, true, true],
      ],
      [true, true, true],
    ],
  )
  listeners.delete(p)
}
