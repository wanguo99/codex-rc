import { check } from './check.mjs'

const key = (root, name) => root.getByRole('button', { name, exact: true })
const input = (p) => p.getByPlaceholder('输入其他操作或答案')
const view = (p) => p.locator('.inline-interaction')
const reads = (p) => p.evaluate(() => window.fixture.reads)
const sent = (p) => p.evaluate(() => window.sends)
const emitted = (p) => p.evaluate(() => window.calls.map(([name]) => name))
const cycle = (p) =>
  p.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done()))))

async function chooseMode(page, automatic) {
  await key(page.getByLabel('工作台工具', { exact: true }), '系统设置').click()
  const dialog = page.getByRole('dialog', { name: '系统设置', exact: true })
  await dialog.getByRole('tab', { name: '交互', exact: true }).click()
  await dialog.getByLabel('待处理交互', { exact: true }).selectOption(String(automatic))
  await key(dialog, '保存设置').click()
  await dialog.getByRole('status').filter({ hasText: '已保存' }).waitFor()
  await key(dialog, '关闭设置').click()
  await dialog.waitFor({ state: 'detached' })
}
export async function presentation(workbench, issue) {
  await workbench(async (ctx) => {
    const { page, windowWrites } = ctx
    await ctx.open()
    await issue(ctx)
    const stack = page.locator('.interaction-window-stack')
    const inline = page.locator('.reader-inline-interaction .inline-interaction')
    await key(stack, '输入').click()
    await input(stack).fill('待办草稿')
    await chooseMode(page, false)
    await inline.getByText('示例问题', { exact: true }).waitFor()
    await stack.waitFor({ state: 'detached' })
    check(
      'W18-682',
      [
        await inline.count(),
        await inline.locator('.request-origin').getAttribute('title'),
        await page.locator('.chat-heading').getByText('项目 A', { exact: true }).isVisible(),
      ],
      [1, '来源会话：项目 A · east · ID: shared', true],
    )
    check(
      'W18-683',
      [await input(inline).inputValue(), await stack.count(), windowWrites.length],
      ['待办草稿', 0, 0],
    )
    await chooseMode(page, true)
    await inline.waitFor({ state: 'detached' })
    await stack.waitFor()
    check('W18-684', [await inline.count(), await stack.count(), windowWrites.length], [0, 1, 0])
  })
}
export async function hidden(page) {
  const result = await page.evaluate(async () => {
    const { interactionKey } = await import('/src/domain/scope.ts')
    const { pending, index, row, scope, store, data } = window.make()
    const show = async (keys) => {
      pending.value = [index(1, [{ ...row, pendingKeys: keys, pendingCount: keys.length }])]
      await window.Vue.nextTick()
    }
    const hidden = () => store.activeInteraction.value?.hiddenKeys ?? null
    await show(['item', 'other'])
    store.interactionDock.value = { isDelivering: (id) => id === interactionKey(scope, 'item') }
    const delivering = hidden()
    store.interactionDock.value = null
    store.closeInlineInteraction('item')
    const one = [hidden(), data.scheduled]
    await show(['other'])
    await show(['item', 'other'])
    const returned = hidden()
    store.closeInlineInteraction()
    return { delivering, one, returned, all: [hidden(), data.scheduled], sent: data.sent.length }
  })
  check('W18-685', [result.delivering, result.sent], [['item'], 0])
  check('W18-687', [result.one, result.sent], [[['item'], 0], 0])
  check('W18-688', [result.all, result.sent], [[null, 1], 0])
  check('W18-689', [result.one[0], result.returned], [['item'], []])
}
export async function filtered(page) {
  const actual = await page.locator('.request-card').allInnerTexts()
  check(
    'W18-686',
    [
      actual.map((text) => text.match(/请回答([a-z]+)/)?.[1]),
      await input(page).first().isEnabled(),
      await input(page).last().isDisabled(),
      await sent(page),
    ],
    [['alpha', 'unknown'], true, true, []],
  )
}

export async function guards(p, setup, patch, question, change, release) {
  const alpha = question()
  for (const [id, description, mode] of [
    ['W18-690', 'connected', { connected: false }],
    ['W18-691', 'complete', { complete: false }],
  ]) {
    await setup(p, true, [alpha])
    const before = await input(p).isEnabled()
    await patch(p, mode)
    check(
      id,
      [
        before,
        await p.evaluate((name) => window.props[name], description),
        await input(p).isDisabled(),
        await key(p, '关闭异步提问').isDisabled(),
        await sent(p),
      ],
      [true, false, true, true, []],
    )
    check(
      'W18-710',
      [
        await view(p).getByText('请求状态待核对。', { exact: true }).isVisible(),
        await view(p).getByRole('alert').count(),
      ],
      [true, 0],
    )
  }
  await setup(p, true, [alpha])
  await change(p, { pause: true })
  await patch(p, { pendingKeys: ['different'] })
  check(
    'W18-692',
    [await reads(p), await input(p).isDisabled(), await key(p, '关闭异步提问').isDisabled(), await sent(p)],
    [2, true, true, []],
  )
  await release(p)
  for (const [id, config] of [
    ['W18-693', { blocked: true }],
    ['W18-694', { permitted: false }],
    ['W18-695', { messagePermitted: false }],
  ]) {
    await setup(p, true, [alpha], config)
    check(
      id,
      [await input(p).isDisabled(), await key(p, '关闭异步提问').isDisabled(), await sent(p)],
      [true, true, []],
    )
    if (config.blocked) {
      check(
        'W18-709',
        [await p.getByText(/存在待核对操作.*先核对/).isVisible(), await p.getByRole('alert').count()],
        [true, 0],
      )
    }
  }
  await setup(p, true, [question('alpha', { submitted: true })])
  check(
    'W18-696',
    [
      await p.getByText('已提交，等待确认').isVisible(),
      await input(p).isDisabled(),
      await key(p, '关闭异步提问').isDisabled(),
      await sent(p),
    ],
    [true, true, true, []],
  )
  await setup(p, true, [question('alpha', { responseDisabled: true })])
  check(
    'W18-697',
    [
      await p.getByText(/当前会话暂不接受答案/).isVisible(),
      await input(p).isDisabled(),
      await key(p, '关闭异步提问').isEnabled(),
      await sent(p),
    ],
    [true, true, true, []],
  )
}

export async function disconnect(p, setup, patch, question, change, release) {
  await setup(p, true, [question()], { pause: true })
  await patch(p, { connected: false })
  await change(p, { pause: false, pending: [question('new')] })
  await release(p)
  await cycle(p)
  check(
    'W18-703',
    [
      await p.evaluate(() => window.signals[0].aborted),
      await reads(p),
      await input(p).count(),
      await sent(p),
    ],
    [true, 1, 0, []],
  )
  await patch(p, { connected: true, pendingKeys: ['new'] })
  await p.getByText('请回答new', { exact: true }).first().waitFor()
  check(
    'W18-705',
    [
      await reads(p),
      await input(p).isEnabled(),
      await p.getByText('请回答alpha', { exact: true }).count(),
      await sent(p),
    ],
    [2, true, 0, []],
  )
}
export async function guardChecks(p, setup, patch, question, change, release, visibility) {
  await guards(p, setup, patch, question, change, release)
  await disconnect(p, setup, patch, question, change, release)
  await remaining(p, setup, question)
  await polling(p, setup, question, patch, visibility, release)
}

// Control only this isolated component's timer and record the requested deadline.
// Wall time, hidden tab scheduling and network latency are not measured here.
export async function polling(p, setup, question, patch, visibility, release) {
  await p.evaluate(() => {
    window.mountedApp?.unmount()
    const wall = Date.now
    const set = window.setTimeout,
      clear = window.clearTimeout
    const timeout = AbortSignal.timeout
    let now = wall(),
      token = 0
    const jobs = new Map()
    const deadlines = []
    window.pollClock = {
      deadlines,
      delays: () => [...jobs.values()].map((j) => j.at - now),
      advance: (ms) => {
        now += ms
        for (const [id, { at, run }] of jobs)
          if (at <= now) {
            jobs.delete(id)
            run()
          }
      },
      restore: () => {
        window.setTimeout = set
        window.clearTimeout = clear
        Date.now = wall
        AbortSignal.timeout = timeout
      },
    }
    Date.now = () => now
    AbortSignal.timeout = (ms) => {
      deadlines.push(ms)
      return timeout(ms)
    }
    window.setTimeout = (fn, ms, ...args) => {
      if (ms !== 3000) return set(fn, ms, ...args)
      jobs.set(--token, { at: now + ms, run: () => fn(...args) })
      return token
    }
    window.clearTimeout = (id) => {
      if (!jobs.delete(id)) clear(id)
    }
  })
  const advance = async (ms) => {
    await p.evaluate((ms) => window.pollClock.advance(ms), ms)
    await cycle(p)
  }
  const delayed = () => p.evaluate(() => window.pollClock.delays())
  try {
    await setup(p, true, [question()], { pause: true })
    check(
      'W18-698',
      [await reads(p), await p.evaluate(() => window.pollClock.deadlines), await delayed()],
      [1, [15000], []],
    )
    check(
      'W18-708',
      [
        await p.getByText('正在核对请求…', { exact: true }).isVisible(),
        await input(p).count(),
        await p.getByRole('alert').count(),
      ],
      [true, 0, 0],
    )
    await patch(p, { revision: 2 })
    await patch(p, { revision: 3 })
    check(
      'W18-700',
      [await reads(p), await p.evaluate(() => window.signals[0].aborted), await delayed()],
      [1, false, []],
    )
    await p.evaluate(() => (window.fixture.pause = false))
    await release(p)
    await input(p).waitFor()
    await input(p).fill('轮询后保留')
    const scheduled = await delayed()
    await advance(2999)
    const before = await reads(p)
    await advance(1)
    check(
      'W18-699',
      [scheduled, before, await reads(p), await input(p).inputValue(), await delayed()],
      [[3000], 1, 2, '轮询后保留', [3000]],
    )
    await visibility(p, 'hidden')
    await advance(3000)
    check(
      'W18-701',
      [await reads(p), await delayed(), await p.evaluate(() => document.visibilityState)],
      [2, [], 'hidden'],
    )
    await visibility(p, 'visible')
    await cycle(p)
    check(
      'W18-702',
      [await reads(p), await delayed(), await input(p).inputValue()],
      [3, [3000], '轮询后保留'],
    )
    await p.evaluate(() => window.mountedApp.unmount())
    const cleared = await delayed()
    await setup(p, true, [question()], { pause: true })
    await p.evaluate(() => window.mountedApp.unmount())
    await release(p)
    await advance(3000)
    check(
      'W18-707',
      [
        cleared,
        await delayed(),
        await reads(p),
        await p.evaluate(() => window.signals[0].aborted),
        await view(p).count(),
      ],
      [[], [], 1, true, 0],
    )
  } finally {
    await p.evaluate(() => window.pollClock.restore())
  }
}
export async function replacement(p, inline) {
  if (!inline) return
  check(
    'W18-704',
    [
      await p.evaluate(() => window.signals.map((signal) => signal.aborted)),
      await input(p).count(),
      await p.evaluate(() => window.props.pendingKeys),
      await sent(p),
    ],
    [[true, false], 0, ['beta'], []],
  )
}
export async function kept(p, inline) {
  if (!inline) return
  check(
    'W18-706',
    [
      await p.evaluate(() => [window.fixture.complete, window.fixture.pending.length]),
      await input(p).inputValue(),
      await input(p).isDisabled(),
      await sent(p),
    ],
    [[false, 0], '未提交的草稿', true, []],
  )
}
export async function readFailed(p, inline) {
  if (!inline) return
  check(
    'W18-711',
    [
      await p.evaluate(() => window.fixture.fail),
      await view(p).getByRole('alert').innerText(),
      await input(p).inputValue(),
      await input(p).isDisabled(),
    ],
    [503, '模拟读取失败', '未提交的草稿', true],
  )
}
export async function recovered(p, inline) {
  if (!inline) return
  check(
    'W18-713',
    [
      await p.evaluate(() => window.fixture.fail),
      await view(p).getByRole('alert').count(),
      await input(p).isEnabled(),
      await input(p).inputValue(),
    ],
    [0, 0, true, '未提交的草稿'],
  )
}
export async function denied(p, inline, fail) {
  if (!inline) return
  const sent = await p.evaluate(() =>
    window.calls.map(([name, scope, cause]) => [
      name,
      scope.target,
      scope.epoch,
      scope.threadId,
      cause.status,
    ]),
  )
  check('W18-712', sent, fail === 503 ? [] : [['denied', 'east', 'e1', 'test', fail]])
}
export async function submitting(p) {
  check(
    'W18-714',
    [
      await view(p).getByRole('status').filter({ hasText: '正在提交' }).isVisible(),
      await input(p).isDisabled(),
      await key(p, '收起异步提问').isDisabled(),
      await key(p, '关闭异步提问').isDisabled(),
      (await sent(p)).length,
    ],
    [true, true, true, true, 1],
  )
}
export async function resolved(p, inline) {
  if (!inline) return
  check(
    'W18-715',
    [await emitted(p), await reads(p), await p.evaluate(() => window.fixture.states.alpha), await sent(p)],
    [['close'], 1, 'confirmed', [['alpha', { answers: { alpha: ['我的回答'] } }, true]]],
  )
}
export async function remaining(p, setup, question) {
  for (const [id, dismiss] of [
    ['W18-716', false],
    ['W18-717', true],
  ]) {
    await setup(p, true, [question(), question('beta')], { confirm: true })
    if (dismiss) await key(p, '关闭异步提问').first().click()
    else {
      await input(p).first().fill('第一答')
      await input(p).first().press('Enter')
    }
    await p.waitForFunction(() => window.fixture.reads === 2)
    const answer = dismiss ? { dismiss: true } : { answers: { alpha: ['第一答'] } }
    check(
      id,
      [
        await sent(p),
        await emitted(p),
        await input(p).count(),
        await p.getByText('请回答beta', { exact: true }).first().isVisible(),
        await input(p).isEnabled(),
      ],
      [[['alpha', answer, true]], [], 1, true, true],
    )
  }
}
export async function notice(p, inline, state) {
  if (!inline) return
  const [id, role, pattern] = {
    changed: ['W18-718', 'status', /本次操作未发送/],
    reject: ['W18-719', 'alert', /模拟提交失败/],
  }[state]
  check(
    id,
    [
      pattern.test(await view(p).getByRole(role).first().innerText()),
      await input(p).inputValue(),
      await reads(p),
      (await sent(p)).length,
    ],
    [true, '我的回答', 2, 1],
  )
}
export async function consumed(p, inline) {
  if (!inline) return
  check(
    'W18-720',
    [
      await reads(p),
      await view(p).getByRole('alert').innerText(),
      await p.evaluate(() => Object.hasOwn(window.drafts.get('alpha'), 'receiptNotice')),
      await sent(p),
    ],
    [2, '上次操作需重新核对', false, []],
  )
}
