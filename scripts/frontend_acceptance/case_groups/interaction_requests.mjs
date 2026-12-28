import { check } from './check.mjs'

// Run the production decoder and domain guard on explicit, single-fault variations.
// A positive control keeps a blanket refusal from satisfying the negative cases.
export async function validate(page, approval, question, asynchronous) {
  const first = question.questions[0]
  const mcp = {
    ...approval,
    method: 'mcpServer/elicitation/request',
    approvalKind: 'mcpTool',
    options: ['accept', 'cancel'],
  }
  const malformed = [
    {},
    [null],
    [{ ...approval, key: 1 }],
    [{ ...approval, method: 1 }],
    [{ ...approval, title: null }],
    [{ ...approval, options: 'accept' }],
    [{ ...approval, options: [1] }],
    [{ ...approval, approvalSource: 'unknown' }],
    [{ ...approval, submitted: 0 }],
    [{ ...approval, responseDisabled: 0 }],
    [{ ...approval, contextIncomplete: 1 }],
    [{ ...question, questions: [{ ...first, options: [{ label: 7 }] }] }],
  ]
  const shape = await page.evaluate(
    async ([invalid, request, valid]) => {
      const { normalizePendingRequests } = await import('/src/adapters/v2/interactions.ts')
      function normalize(rows) {
        try {
          return normalizePendingRequests(rows).map((item) => item.key)
        } catch (error) {
          return error.message
        }
      }
      return [invalid.map(normalize), normalize([request, { ...request, title: 'second' }]), normalize(valid)]
    },
    [malformed, approval, [approval, { ...question, key: 'other' }]],
  )
  check(
    'W18-001',
    [shape[0], shape[2]],
    [Array(malformed.length).fill('交互请求格式不兼容。'), [approval.key, 'other']],
  )
  check('W18-002', [shape[1], shape[2]], ['交互请求标识重复。', [approval.key, 'other']])
  const unknown = '无法核验此请求，请在原终端处理。'
  const version = '缺少有效的请求版本，请刷新后核对或返回原终端。'
  const variants = [
    ['W18-003', { ...approval, contextVersion: null }, version],
    ...['a'.repeat(63), 'a'.repeat(65), 'A'.repeat(64), 'g'.repeat(64)].map((contextVersion) => [
      'W18-004',
      { ...approval, contextVersion },
      version,
    ]),
    ['W18-005', { ...asynchronous, contextVersion: null }, '当前暂不能作答。', true],
    ['W18-006', { ...approval, method: 'unknown' }],
    ['W18-007', { ...approval, key: '' }],
    ['W18-008', { ...approval, options: ['acceptAlways'] }],
    ['W18-009', { ...approval, questions: [first] }],
    ['W18-010', { ...question, options: ['accept'] }],
    ['W18-011', { ...question, questions: [first, { ...first, question: '另一题' }] }],
    ['W18-012', { ...question, questions: [{ ...first, id: '' }] }],
    ['W18-012', { ...question, questions: [{ ...first, question: '' }] }],
    ['W18-013', { ...question, questions: [] }],
    ['W18-014', { ...question, contextIncomplete: true }],
    ['W18-015', { ...approval, approvalKind: 'unknown' }],
    ['W18-016', { ...mcp, approvalKind: null }, '此 MCP 请求需要在原 Codex 客户端处理。'],
    ['W18-017', { ...mcp, options: ['cancel'] }],
    ['W18-018', { ...mcp, options: ['accept'] }],
    ['W18-019', { ...mcp, questions: [first] }],
    ['W18-020', { ...mcp, contextIncomplete: true }],
  ]
  const observed = await page.evaluate(
    async ([requests, valid]) => {
      const { interactionIssue, canDismissAsync } = await import('/src/domain/interactionWindows.ts')
      const { requireCurrentInteraction } = await import('/src/application/commands/index.ts')
      return requests.map((request) => {
        const answer = request.questions?.length ? { answers: { q: ['example'] } } : { choice: 'accept' }
        let rejected = false
        try {
          requireCurrentInteraction(request, answer, [request], true, true)
        } catch {
          rejected = true
        }
        return [interactionIssue(request), canDismissAsync(request), rejected, valid.map(interactionIssue)]
      })
    },
    [variants.map(([, input]) => input), [approval, question, asynchronous, mcp]],
  )
  for (const [index, [id, , issue = unknown, canDismiss = false]] of variants.entries()) {
    check(id, observed[index], [issue, canDismiss, true, ['', '', '', '']])
  }
}
export async function presentation(page, mode, isQuestion, activation) {
  if (mode === 'dock' || activation !== 'click') return
  const id = { inline: 'W18-022', expanded: 'W18-021' }[mode]
  const origin = page.locator('.request-origin')
  if (isQuestion) await origin.hover()
  const card = page.locator('.request-card')
  const title = await card.locator('.request-heading strong').textContent()
  check(
    id,
    [
      title,
      await card.locator('.request-caption').textContent(),
      await origin.getAttribute('title'),
      await origin.isVisible(),
      await page
        .locator(mode === 'inline' ? '.inline-interaction-panel' : '.interaction-expanded')
        .isVisible(),
    ],
    [
      isQuestion ? '模拟问题' : '模拟审批',
      '等待你的处理',
      '来源会话：示例 · 测试设备 · ID: test',
      isQuestion,
      true,
    ],
  )
}
export async function contextIssue(page, reason) {
  const [id, pattern, enabled] = {
    oversize: ['W18-024', /超过完整/, 2],
    missing: ['W18-025', /尚未取得完整/, 2],
    unsupported: ['W18-026', /暂不支持远程/, 0],
  }[reason]
  const options = page.locator('.option')
  check(
    id,
    [
      pattern.test(await page.locator('.request-content').innerText()),
      await options.locator('span:nth-child(2)').allTextContents(),
      await page.locator('.option:enabled').count(),
      await page.locator('.option.chosen').count(),
      await page.evaluate(() => window.calls.length),
    ],
    [true, ['拒绝', '拒绝并中断'], enabled, 0, 0],
  )
}
export async function submitted(page, approval, patch) {
  await patch(page, { request: { ...approval, submitted: true } })
  const card = page.locator('.request-card.submitted')
  check(
    'W18-023',
    [
      await card.isVisible(),
      await card.locator('.request-caption').innerText(),
      await card.locator('.option').count(),
      await card.locator('.option:enabled').count(),
      await page.evaluate(() => window.calls.length),
    ],
    [true, '已提交，等待确认', 4, 0, 0],
  )
}

export async function badges(page) {
  const actual = await page.evaluate(() => {
    const { store, pending, index, scope, versions, row, archived, data } = window.make()
    const current = { ...scope, thread: { needsAttention: false, pendingKeys: [] } }
    const stale = { ...scope, thread: { needsAttention: true, pendingKeys: ['old'] } }
    const badge = (entry) => store.rowAttention(entry)
    const muted = badge({ ...current, muted: true })
    const verified = badge(current)
    pending.value = [index(1, [])]
    const cleared = badge(stale)
    const uncertain = badge({ ...stale, thread: { ...stale.thread, pendingUncertain: true } })
    const unkeyed = badge({ ...stale, thread: { needsAttention: true } })
    const fallback = []
    for (const invalid of [{ complete: false }, { revision: 0 }, { epoch: 'retired' }]) {
      pending.value = [{ ...index(1, [row]), ...invalid }]
      fallback.push(badge(current))
    }
    pending.value = [index(2, [row])]
    const ahead = badge(current)
    versions.value.east.revision = 3
    const older = badge(current)
    archived.value = true
    pending.value = [index(3, [row])]
    return {
      muted,
      verified,
      cleared,
      uncertain,
      unkeyed,
      fallback,
      ahead,
      older,
      archived: badge(current),
      writes: data.sent.length,
    }
  })
  check(
    'W18-660',
    [
      actual.verified,
      actual.cleared,
      actual.fallback,
      actual.ahead,
      actual.older,
      actual.archived,
      actual.writes,
    ],
    [true, false, [false, false, false], true, false, false, 0],
  )
  check('W18-661', [actual.uncertain, actual.cleared], [true, false])
  check('W18-662', [actual.unkeyed, actual.cleared], [true, false])
  check('W18-663', [actual.muted, actual.verified], [false, true])
}
const region = (page) => page.getByRole('region', { name: '待处理交互列表' })
export async function filtered(page, search, sessionRow) {
  const alerts = region(page).getByRole('button')
  check(
    'W18-664',
    [
      await search.inputValue(),
      await sessionRow('项目 A').count(),
      await alerts.count(),
      (await alerts.innerText()).replace(/\s/g, ''),
    ],
    ['项目 B', 0, 1, '项目A·east·1条待处理'],
  )
}
export async function outsidePage(workbench) {
  const gate = Promise.withResolvers()
  const seen = Promise.withResolvers()
  await workbench(
    async ({ page, windowWrites, sessionRow, controls, updateAttention }) => {
      const row = sessionRow('项目 B')
      const alerts = region(page)
      const preparing = page.getByText(/west · 正在加载会话/)
      try {
        const initial = await seen.promise
        await preparing.waitFor()
        check(
          'W18-667',
          [
            initial.complete,
            initial.items[0]?.threadId,
            await row.count(),
            await alerts.count(),
            await preparing.isVisible(),
          ],
          [true, 'shared', 0, 0, true],
        )
      } finally {
        gate.resolve()
      }
      await preparing.waitFor({ state: 'detached' })
      const item = alerts.getByRole('button')
      await item.waitFor()
      const label = (await item.innerText()).replace(/\s/g, '')
      check(
        'W18-665',
        [
          await row.count(),
          (await page.getByRole('button', { name: /^加载更多会话/ }).count()) > 0,
          await item.count(),
          label.includes('项目B·west·1条待处理'),
        ],
        [0, true, 1, true],
      )
      controls.incompletePending = true
      updateAttention(false)
      await item.filter({ hasText: '待核对' }).waitFor()
      check(
        'W18-666',
        [
          label.endsWith('（待核对）'),
          (await item.innerText()).replace(/\s/g, '') === label + '（待核对）',
          windowWrites.length,
        ],
        [false, true, 0],
      )
    },
    {},
    async ({ page, controls, updateAttention }) => {
      await page.addInitScript(() =>
        localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ autoInteractionPopup: false })),
      )
      controls.omitWestPage = true
      updateAttention(true, undefined, false)
      await page.route('**/targets/west/preferences', async (route) => {
        await gate.promise
        return route.fallback()
      })
      page.waitForResponse('**/targets/west/pending').then(
        (response) => seen.resolve(response.json()),
        (err) => seen.reject(err),
      )
    },
    { expectedRows: 2 },
  )
}
const relevant = (reads) =>
  reads.filter((path) => path.endsWith('/targets/east/threads/shared/interactions')).length
export async function entered(ctx, automatic, origin, how, target) {
  const id = {
    row: { click: 'W18-668', Enter: 'W18-669', Space: 'W18-670', tap: 'W18-671' },
    offList: { click: 'W18-672', Enter: 'W18-673', Space: 'W18-674', tap: 'W18-675' },
  }[origin][how]
  const { page, windowWrites, reads } = ctx
  const location = page.locator(automatic ? '.interaction-window-stack' : '.reader-inline-interaction')
  const destination = automatic
    ? (await page.locator('.reader-inline-interaction').count()) === 0
    : await page.locator('.chat-heading').getByText('项目 A', { exact: true }).isVisible()
  check(
    id,
    [
      await location.isVisible(),
      destination,
      await target.getByText('示例问题', { exact: true }).first().isVisible(),
      relevant(reads) > 0,
      windowWrites.length,
    ],
    [true, true, true, true, 0],
  )
}
const previousReads = new WeakMap()
export function beforeHeader(ctx) {
  previousReads.set(ctx, relevant(ctx.reads))
}
export async function header(ctx, how, target) {
  const id = { click: 'W18-676', Enter: 'W18-677', Space: 'W18-678', tap: 'W18-679' }[how]
  check(
    id,
    [
      await target.isVisible(),
      await ctx.page.locator('.chat-heading').getByText('项目 A', { exact: true }).isVisible(),
      relevant(ctx.reads) > previousReads.get(ctx),
      ctx.windowWrites.length,
    ],
    [true, true, true, 0],
  )
}
export async function restored(page, automatic, field, windowWrites) {
  const id = automatic ? 'W18-680' : 'W18-681'
  const view = page.locator(automatic ? '.interaction-window-stack' : '.reader-inline-interaction')
  const placed = automatic
    ? await page.locator('.thread-row').filter({ hasText: '项目 B' }).first().isVisible()
    : await page.locator('.chat-heading').getByText('项目 A', { exact: true }).isVisible()
  check(
    id,
    [placed, await view.isVisible(), await field.inputValue(), windowWrites.length],
    [true, true, '已输入', 0],
  )
}
const front = new WeakMap()
export async function selectedElsewhere(ctx, text, picked, full, mobile) {
  front.set(ctx, [
    await picked(),
    await text.isVisible(),
    await full(ctx.page).count(),
    ctx.page.viewportSize().width === 390,
    mobile,
  ])
}
export async function retainedElsewhere(ctx, attention, mobile) {
  const id = mobile ? 'W18-953' : 'W18-952'
  check(
    id,
    [front.get(ctx), await attention.isEnabled(), ctx.windowWrites.length, ctx.commandWrites.length],
    [['项目 B', true, 0, mobile, mobile], true, 0, 0],
  )
}
