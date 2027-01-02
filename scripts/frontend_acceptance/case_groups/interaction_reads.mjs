import { check } from './check.mjs'

const field = (p) => p.getByPlaceholder('输入其他操作或答案')
const front = (p) => p.locator('.interaction-dock')
const banner = (p) => p.locator('.interaction-banner-main')
const count = (p) => p.evaluate(() => window.fixture.reads)
const writes = (p) => p.evaluate(() => window.sends.length)
const read = (p) => p.evaluate(() => window.host.open(window.props.sources[0]))
const aborted = (p) => p.evaluate(() => window.signals.at(-1).aborted)

export async function schedule(p, inline, setup, question, change, index, waitRead, release, tick) {
  if (inline) return
  await p.clock.install()
  await setup(p, false)
  await index(p, [question()])
  await index(p, [question()])
  check('W18-638', [await count(p), await p.evaluate(() => window.props.sources[0].revision)], [1, 3])
  await p.clock.fastForward(3100)
  await waitRead(p, 2)
  const due = await count(p)
  await p.getByRole('button', { name: '收起异步提问', exact: true }).click()
  await p.clock.fastForward(3200)
  check('W18-637', [due, await count(p), await front(p).count()], [2, 2, 0])
  await setup(p, false)
  await change(p, { pause: true })
  await index(p, [question(), question('beta')])
  await waitRead(p, 2)
  await index(p, [question(), question('beta'), question('gamma')])
  check(
    'W18-639',
    [await count(p), await p.evaluate(() => window.unlock.length), await aborted(p)],
    [2, 1, false],
  )
  await change(p, { pause: false })
  await release(p)
  await waitRead(p, 3)
  check('W18-639', [await p.locator('.interaction-stack-preview').count(), await writes(p)], [2, 0])
  await setup(p, false, [question()], { delay: true })
  await banner(p).click()
  await field(p).fill('只答复一次')
  await field(p).press('Enter')
  await index(p, [question(), question('beta')])
  const before = [await count(p), await writes(p)]
  await release(p)
  await waitRead(p, 2)
  await tick(p)
  check(
    'W18-640',
    [before, await writes(p), (await front(p).innerText()).includes('请回答beta')],
    [[1, 1], 1, true],
  )
  await setup(p, false, [question(), question('beta')])
  await change(p, { pause: true })
  await index(p, [question('beta'), question()])
  await waitRead(p, 2)
  await banner(p).click()
  check(
    'W18-642',
    [await count(p), await field(p).isDisabled(), await p.evaluate(() => window.props.sources[0].keys)],
    [2, true, ['beta', 'alpha']],
  )
  await change(p, { pause: false })
  await release(p)
  await tick(p)
  check('W18-642', [await field(p).isEnabled(), await writes(p)], [true, 0])
}

export async function background(p, inline) {
  if (inline) return
  check(
    'W18-641',
    [
      await p.evaluate(() => [document.visibilityState, window.fixture.reads, window.unlock.length]),
      await field(p).inputValue(),
    ],
    [['hidden', 2, 0], '未提交的草稿'],
  )
}
export async function stale(p, inline) {
  if (inline) return
  check(
    'W18-643',
    [
      await count(p),
      await field(p).count(),
      await p.evaluate(() => [window.props.sources[0].keys, window.unlock.length]),
      await writes(p),
    ],
    [2, 0, [['beta'], 1], 0],
  )
}
export async function partial(p, inline) {
  if (inline) return
  check(
    'W18-644',
    [
      (await front(p).innerText()).includes('请回答beta'),
      await field(p).inputValue(),
      await field(p).isDisabled(),
      await writes(p),
    ],
    [true, '未提交的草稿', true, 0],
  )
}

export async function source(p, inline, setup, question, approval, change, index, waitRead, release, tick) {
  if (inline) return
  await setup(p, false)
  await banner(p).click()
  await field(p).fill('暂停核对')
  await change(p, { attention: true, pending: [] })
  await read(p)
  await waitRead(p, 2)
  check(
    'W18-645',
    [
      (await front(p).innerText()).includes('待核对'),
      await field(p).inputValue(),
      await field(p).isDisabled(),
      await writes(p),
    ],
    [true, '暂停核对', true, 0],
  )
  await setup(p, false, [question('alpha', { responseDisabled: true }), approval])
  await banner(p).click()
  await field(p).fill('只撤下本题')
  await field(p).press('Enter')
  const waiting = await p.evaluate(() => window.fixture.previews)
  await index(p, [approval])
  check(
    'W18-646',
    [
      waiting,
      await p.evaluate(() => window.fixture.previews),
      await field(p).count(),
      await p.getByRole('button', { name: '同意本次', exact: true }).isVisible(),
      await writes(p),
    ],
    [1, 0, 0, true, 0],
  )
  await change(p, { pending: [], attention: false })
  await read(p)
  await tick(p)
  check(
    'W18-647',
    [await front(p).count(), await p.evaluate(() => window.calls.map((row) => row[0])), await writes(p)],
    [0, ['resolved'], 0],
  )
  await setup(p, false)
  await banner(p).click()
  await field(p).fill('旧版本')
  await p.evaluate(() =>
    window.drafts.set('alpha', window.Vue.reactive({ values: { alpha: '新版本' }, candidates: {} })),
  )
  await change(p, { pending: [question('alpha', { contextVersion: 'd'.repeat(64) })] })
  await read(p)
  await waitRead(p, 2)
  check(
    'W18-648',
    [await field(p).inputValue(), await field(p).isEditable(), await writes(p)],
    ['新版本', true, 0],
  )
  const merged = await p.evaluate(async () => {
    const { reuseInteractionSnapshot } = await import('/src/domain/interactionWindows.ts')
    const pending = JSON.parse(JSON.stringify(window.fixture.pending))
    const first = {
      pending,
      drafts: window.drafts,
      complete: true,
      permitted: true,
      messagePermitted: true,
      blocked: false,
      needsAttention: true,
    }
    const next = { ...first, pending: structuredClone(pending) }
    const same = reuseInteractionSnapshot(first, next)
    const limited = reuseInteractionSnapshot(first, { ...next, permitted: false })
    const changed = reuseInteractionSnapshot(first, { ...next, drafts: new Map([['alpha', { values: {} }]]) })
    return [
      same === first,
      same.pending[0] === first.pending[0],
      limited === first,
      limited.permitted,
      changed === first,
    ]
  })
  check('W18-649', merged, [true, true, false, false, false])
  await change(p, { pause: true })
  await read(p)
  await waitRead(p, 3)
  await change(p, { status: 'waiting' })
  await tick(p)
  check(
    'W18-655',
    [
      await aborted(p),
      await field(p).isDisabled(),
      await field(p).inputValue(),
      (await front(p).innerText()).includes('请求状态待核对'),
    ],
    [true, true, '新版本', true],
  )
  await release(p)
  await change(p, { pause: false, status: 'ready' })
  await waitRead(p, 4)
  check(
    'W18-656',
    [await aborted(p), await field(p).isEditable(), await field(p).inputValue(), await writes(p)],
    [false, true, '新版本', 0],
  )
  await change(p, { pause: true })
  await read(p)
  await waitRead(p, 5)
  await change(p, { status: 'gone' })
  await tick(p)
  await release(p)
  await tick(p)
  check('W18-657', [await aborted(p), await front(p).count(), await writes(p)], [true, 0, 0])
  await setup(p, false)
  await change(p, { automatic: false })
  await tick(p)
  const hidden = await front(p).count()
  await change(p, { automatic: true })
  await tick(p)
  check('W18-659', [hidden, await front(p).count(), await count(p), await writes(p)], [0, 1, 2, 0])
}
export async function transient(p, inline) {
  if (inline) return
  check(
    'W18-650',
    [
      await front(p).getByRole('alert').first().innerText(),
      await field(p).inputValue(),
      await field(p).isDisabled(),
      await writes(p),
    ],
    ['模拟读取失败', '未提交的草稿', true, 0],
  )
}
export async function denied(p, inline, fail) {
  if (inline || fail === 503) return
  const state = [
    await p.evaluate(() => window.calls.map((r) => r[0])),
    await front(p).count(),
    await writes(p),
  ]
  const expected = [['denied'], 0, 0]
  if (fail === 401) {
    check('W18-651', state, expected)
  } else if (fail === 403) {
    check('W18-652', state, expected)
  } else if (fail === 404) {
    check('W18-653', state, expected)
  }
}
export async function empty(p) {
  check(
    'W18-654',
    [
      (await front(p).innerText()).includes('请稍候或在原终端处理'),
      await front(p).locator('.request-card').count(),
      await writes(p),
    ],
    [true, 0, 0],
  )
}
export async function renamed(p) {
  check(
    'W18-658',
    [(await front(p).innerText()).includes('新标题 · 新环境'), await count(p), await writes(p)],
    [true, 7, 0],
  )
}
