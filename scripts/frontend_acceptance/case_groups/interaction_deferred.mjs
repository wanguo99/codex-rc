import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const input = (p) => p.getByPlaceholder('输入其他操作或答案')
const front = (p) => p.locator('.interaction-dock')
const badge = (p) => p.locator('.interaction-deferred-answer [role=status]')
const parked = (p) => p.evaluate(() => [window.fixture.previews, window.sends])
const queue = (p) => button(p, '排队提交')
const delivery = (id, text) => [id, { answers: { [id]: [text] } }, true]

export async function candidate(p, how) {
  const state = [
    await input(p).inputValue(),
    await p.locator('.option.chosen .option-indicator').innerText(),
    await parked(p),
  ]
  const expected = ['默认', '✓', [0, []]]
  if (how === 'click') {
    check(
      'W18-495',
      [
        await input(p).isEnabled(),
        await queue(p).isEnabled(),
        (await front(p).innerText()).includes('会话有待处理审批'),
        await p.locator('.interaction-stack-preview').count(),
      ],
      [true, true, true, 1],
    )
    check('W18-499', state, expected)
  } else if (how === 'Enter') {
    check('W18-500', state, expected)
  } else if (how === 'Space') {
    check('W18-501', state, expected)
  }
}

export async function enqueued(p, how) {
  const state = [
    await parked(p),
    await input(p).count(),
    await button(p, '同意本次').isVisible(),
    await queue(p).count(),
  ]
  const expected = [[1, []], 0, true, 0]
  if (how === 'input') {
    check('W18-502', state, expected)
  } else if (how === 'click') {
    check('W18-503', state, expected)
    check(
      'W18-506',
      [
        await badge(p).innerText(),
        await badge(p).getAttribute('title'),
        await button(p, '取消排队').isEnabled(),
      ],
      ['答案将在会话可接收时发送', '示例', true],
    )
  } else if (how === 'Enter') {
    check('W18-504', state, expected)
  } else if (how === 'Space') {
    check('W18-505', state, expected)
  }
}

export async function cancelled(p, how) {
  const state = [
    await parked(p),
    await input(p).isEditable(),
    await input(p).inputValue(),
    await badge(p).count(),
    await p.locator('.interaction-stack-preview').count(),
  ]
  const expected = [[0, []], true, '默认', 0, 1]
  if (how === 'click') {
    check('W18-509', state, expected)
  } else if (how === 'Enter') {
    check('W18-510', state, expected)
  } else if (how === 'Space') {
    check('W18-511', state, expected)
  }
}

export async function muted(p, how, change, tick) {
  if (how !== 'click') return
  await change(p, { notify: false })
  await tick(p)
  check(
    'W18-507',
    [
      await badge(p).count(),
      await parked(p),
      await front(p).count(),
      await p.evaluate(() => window.fixture.automatic),
    ],
    [0, [1, []], 0, true],
  )
}

export async function inline(p) {
  check(
    'W18-508',
    [
      await parked(p),
      await badge(p).count(),
      await input(p).count(),
      await p.evaluate(() => window.fixture.automatic),
    ],
    [[1, []], 0, 0, false],
  )
}

export async function held(p) {
  check(
    'W18-514',
    [await parked(p), await p.evaluate(() => [window.props.busy, window.fixture.pending.map((i) => i.key)])],
    [
      [1, []],
      [true, ['alpha']],
    ],
  )
}

export async function released(p, how) {
  const sent = await parked(p)
  const expected = [0, [delivery('alpha', '保留答案')]]
  if (how === 'click') {
    check('W18-513', [await p.evaluate(() => window.props.busy), sent], [false, expected])
  } else if (how === 'Enter') {
    check(
      'W18-516',
      [await p.evaluate(() => window.fixture.pending[0].dismissVersion === 'd'.repeat(64)), sent],
      [true, expected],
    )
  }
}

export async function blocked(p, inline) {
  const state = [
    await queue(p).count(),
    await input(p).isDisabled(),
    await button(p, '关闭异步提问').isEnabled(),
    await parked(p),
  ]
  if (inline) {
    check('W18-498', state, [0, true, true, [0, []]])
  } else {
    check('W18-496', state, [0, true, true, [0, []]])
  }
}

export async function invalid(p, setup, question, approval) {
  const bad = question('alpha', { responseDisabled: true })
  bad.questions[0].id = ''
  await setup(p, false, [bad, approval])
  await p.locator('.interaction-banner-main').click()
  check(
    'W18-497',
    [
      await queue(p).count(),
      await p.locator('.request-card input:enabled,.request-card textarea:enabled').count(),
      await parked(p),
      await front(p).isVisible(),
    ],
    [0, 0, [0, []], true],
  )
}

export async function rescan(p, setup, question, approval, change, index, tick, release) {
  const blocked = (key) => question(key, { responseDisabled: true })
  await setup(p, false, [blocked('one'), blocked('two'), approval], { delay: true })
  for (const key of ['one', 'two']) {
    await p.locator('.interaction-banner-main').click()
    await input(p).fill(key)
    await queue(p).click()
  }
  await change(p, { messagePermitted: false })
  const ready = [question('one'), question('two')]
  await index(p, ready)
  check('W18-512', [await parked(p), await badge(p).count()], [[2, []], 2])
  await change(p, { messagePermitted: true })
  await index(p, ready)
  await p.waitForFunction(() => window.unlock.length === 1)
  const first = delivery('one', 'one')
  const second = delivery('two', 'two')
  check('W18-512', [await parked(p), await badge(p).count()], [[1, [first]], 1])
  await release(p)
  await p.waitForFunction(() => window.unlock.length === 1)
  check('W18-515', await parked(p), [0, [first, second]])
  await release(p)
  await tick(p)
  check('W18-515', [await parked(p), await badge(p).count()], [[0, [first, second]], 0])
}

export async function stale(p) {
  const result = await p.evaluate(async () => {
    const { store, scope, data, pending, index, versions, draft } = window.make()
    const held = await draft()
    held.values.q = '待交付'
    const earlier = await store.readIndex(scope, new AbortController().signal)
    versions.value.east.revision = 3
    data.nextIndex = async () =>
      new Promise((done) => {
        data.finish = () => done(index(3))
      })
    const before = pending.value[0]
    store.publishIndex({ ...earlier, index: index(1, []) })
    await window.Vue.nextTick()
    const state = [
      pending.value[0] === before,
      pending.value[0].items[0]?.pendingKeys,
      data.signals.length,
      (await draft()) === held,
      held.values.q,
      data.sent.length,
    ]
    data.finish()
    await new Promise((resolve) => setTimeout(resolve, 0))
    return [state, pending.value[0].revision, data.sent.length]
  })
  check('W18-517', result, [[true, ['item'], 2, true, '待交付', 0], 3, 0])
}

export async function discarded(p, why) {
  const state = [
    await parked(p),
    await badge(p).count(),
    await p.evaluate(() => window.calls.map((r) => r[0])),
  ]
  const gone = [[0, []], 0, []]
  if (why === 'context') {
    check(
      'W18-518',
      [state, (await front(p).innerText()).includes('请按最新内容作答'), await input(p).isEditable()],
      [gone, true, true],
    )
  } else if (why === 'revision') {
    check(
      'W18-519',
      [state, (await front(p).innerText()).includes('排队答案未发送'), await input(p).isEditable()],
      [gone, true, true],
    )
  } else if (why === 'removed') {
    check(
      'W18-520',
      [state, await input(p).count(), await button(p, '同意本次').isVisible()],
      [gone, 0, true],
    )
  } else if (why === 'unavailable') {
    check(
      'W18-521',
      [state, (await front(p).innerText()).includes('连接或登录状态已变化'), await input(p).inputValue()],
      [gone, true, '排队中的文本'],
    )
  } else if (why === 'done') {
    check('W18-522', [state, await front(p).count()], [[[0, []], 0, ['resolved']], 0])
  } else if (why === 'gone') {
    check('W18-523', [state, await front(p).count()], [gone, 0])
  } else if (why === 'clear') {
    check('W18-524', [state, await front(p).count()], [gone, 0])
  } else if (why === 'unmount') {
    check('W18-525', [state, await p.locator('#app *').count()], [gone, 0])
  }
}
