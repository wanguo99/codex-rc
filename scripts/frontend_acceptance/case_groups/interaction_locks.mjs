import { check } from './check.mjs'
const textInput = (p) => p.getByPlaceholder('输入其他操作或答案')
const front = (p) => p.locator('.interaction-dock')
const banner = (p) => p.locator('.interaction-banner-main')
const writes = (p) => p.evaluate(() => window.sends.length)

export async function guard(p, request) {
  const rows = await p.evaluate(async (request) => {
    const { useDockDelivery } = await import('/src/features/interactions/useDockDelivery.ts')
    const { keyOf } = await import('/src/features/interactions/dock.ts')
    const { effectScope } = window.Vue
    const run = async (variant) => {
      const scope = { target: 'east', epoch: 'a', threadId: 't' }
      const key = keyOf(scope)
      const ctl = new AbortController()
      const item = { ...request, submitted: variant === 'submitted' }
      const snapshot = {
        permitted: variant !== 'respond',
        messagePermitted: variant !== 'message',
        pending: [item],
        blocked: variant === 'blocked',
      }
      const draft = { values: { alpha: '输入' } }
      const group = {
        source: { scope, keys: [item.key] },
        snapshot,
        drafts: new Map([[item.key, draft]]),
        notices: new Map(),
        windowErrors: new Map(),
        mustVerify: variant === 'stale',
        lastStatus: 'ready',
      }
      const hidden = new Set()
      const actions = []
      const stop = effectScope()
      let release
      const dock = stop.run(() =>
        useDockDelivery(
          {
            status: () => (variant === 'waiting' ? 'waiting' : 'ready'),
            responseState: () => (variant === 'unsettled' ? 'unknown' : undefined),
            busy: variant === 'busy',
            respond: async (s, i, v, current) => {
              actions.push({ s, i, v, current })
              await new Promise((resolve) => {
                release = resolve
              })
              return { state: 'confirmed' }
            },
          },
          {
            groups: new Map([[key, group]]),
            reads: new Map([[key, ctl]]),
            hidden,
            front: () => ({
              group: variant === 'group' ? { ...group } : group,
              request: variant === 'other' ? { ...item, key: 'other' } : item,
            }),
            activeRequests: () => true,
            restoreFocus: () => {},
            hide: (id) => hidden.add(id),
            pump: () => {},
            resolved: () => {},
          },
        ),
      )
      const dismiss = variant === 'dismiss'
      const answer = dismiss ? { dismiss: true } : { answers: { alpha: ['输入'] } }
      dock.answer(group, item.key, answer)
      const before = [actions.length, ctl.signal.aborted, dock.hasDelivery(group)]
      if (!actions.length) {
        stop.stop()
        return before
      }
      dock.answer(group, item.key, answer)
      const { s, i, v, current } = actions[0]
      const same = [
        s === scope,
        i === item,
        v,
        current(),
        group.drafts.get('alpha') === draft,
        actions.length,
      ]
      snapshot.pending[0] = { ...item }
      snapshot.pending[0][dismiss ? 'contextVersion' : 'dismissVersion'] = 'c'.repeat(64)
      const still = current()
      snapshot.pending[0][dismiss ? 'dismissVersion' : 'contextVersion'] = 'd'.repeat(64)
      const stale = current()
      release()
      await window.Vue.nextTick()
      await window.Vue.nextTick()
      stop.stop()
      return [before, same, still, stale, hidden.size]
    }
    const rows = {}
    for (const kind of [
      'other',
      'group',
      'busy',
      'waiting',
      'stale',
      'respond',
      'message',
      'blocked',
      'unsettled',
      'submitted',
      'answer',
      'dismiss',
    ])
      rows[kind] = await run(kind)
    return rows
  }, request)
  const denied = [0, false, false]
  check('W18-619', [rows.other, rows.group], [denied, denied])
  check('W18-620', [rows.answer[1][5], rows.dismiss[1][5]], [1, 1])
  check('W18-621', rows.busy, denied)
  check('W18-622', [rows.waiting, rows.stale], [denied, denied])
  check('W18-623', [rows.respond, rows.message], [denied, denied])
  check('W18-624', [rows.blocked, rows.unsettled], [denied, denied])
  check('W18-625', rows.submitted, denied)
  const once = (value) => [[1, true, true], [true, true, value, true, true, 1], true, false, 0]
  check('W18-626', rows.answer, once({ answers: { alpha: ['输入'] } }))
  check('W18-627', rows.dismiss, once({ dismiss: true }))
}

export async function submitted(p, mode) {
  if (mode === 'dock') {
    check('W18-625', [(await front(p).innerText()).includes('已提交，等待确认'), await writes(p)], [true, 0])
  }
}

export async function returning(p, inline, state, host) {
  if (inline) return
  const sent = await p.evaluate(() => [window.sends, window.calls.map((r) => r[0]), window.fixture.reads])
  const once = [['alpha', { answers: { alpha: ['我的回答'] } }, true]]
  if (state === 'confirm') {
    check('W18-628', [await host(p).count(), sent], [0, [once, ['resolved'], 1]])
  } else if (state === 'awaiting_confirmation' || state === 'submitting') {
    check('W18-629', [await host(p).count(), sent], [0, [once, [], 2]])
  } else {
    const expected = [[once, [], 2], '我的回答', true]
    const details = [sent, await textInput(p).inputValue(), await textInput(p).isEditable()]
    if (state === 'changed') {
      check(
        'W18-632',
        [
          details,
          (await host(p).getByRole('status').first().innerText()).includes('本次操作未发送'),
          await host(p).getByRole('alert').count(),
        ],
        [expected, true, 0],
      )
    } else if (state === 'reject') {
      check(
        'W18-633',
        [details, await host(p).getByRole('alert').first().innerText()],
        [expected, '模拟提交失败'],
      )
    }
  }
}

export async function scope(p, setup, question, approval, change, tick) {
  const next = question('alpha', {
    dismissVersion: 'c'.repeat(64),
    questions: [{ id: 'alpha', question: '请复核新修订', isOther: true }],
  })
  await setup(p, false, [question()], { delay: true })
  await p.getByRole('button', { name: '关闭异步提问', exact: true }).click()
  const hidden = await front(p).count()
  await change(p, { pending: [next] })
  await p.evaluate(() => window.unlock.shift()())
  await banner(p).waitFor()
  check(
    'W18-630',
    [
      hidden,
      (await front(p).innerText()).includes('请复核新修订'),
      await p.evaluate(() => [window.sends, window.fixture.reads]),
    ],
    [0, true, [[['alpha', { dismiss: true }, true]], 2]],
  )
  await setup(p, false, [approval, question()])
  await change(p, { states: { confirm: 'confirmed' } })
  await tick(p)
  const after = await front(p).innerText()
  await change(p, { states: {} })
  await tick(p)
  check(
    'W18-631',
    [after.includes('请回答alpha'), await p.locator('.interaction-stack-preview').count(), await writes(p)],
    [true, 0, 0],
  )
}

export async function uncertain(p) {
  check(
    'W18-634',
    [
      (await front(p).getByRole('alert').first().innerText()).includes('请勿重复提交'),
      await textInput(p).isDisabled(),
      await writes(p),
    ],
    [true, true, 0],
  )
}
export async function incomplete(p, inline) {
  if (inline) return
  check(
    'W18-635',
    [
      await textInput(p).inputValue(),
      await textInput(p).isDisabled(),
      (await front(p).innerText()).includes('待核对'),
      await writes(p),
    ],
    ['未提交的草稿', true, true, 0],
  )
}
export async function receipt(p, inline, setup, change, release, waitRead, tick) {
  if (inline) return
  await setup(p, false)
  await p.getByRole('button', { name: '收起异步提问', exact: true }).click()
  const before = await front(p).count()
  await change(p, { pause: true })
  await p.evaluate(() => {
    window.drafts.get('alpha').receiptNotice = '延迟到达的回执'
  })
  await waitRead(p, 2)
  await banner(p).click()
  check(
    'W18-636',
    [
      before,
      await textInput(p).isDisabled(),
      await front(p).getByRole('alert').innerText(),
      await p.evaluate(() => window.drafts.get('alpha').receiptNotice),
    ],
    [0, true, '延迟到达的回执', undefined],
  )
  await change(p, { pause: false })
  await release(p)
  await tick(p)
  check(
    'W18-636',
    [await textInput(p).isEnabled(), await writes(p), await p.evaluate(() => window.fixture.reads)],
    [true, 0, 2],
  )
}
