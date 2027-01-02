import { check } from './check.mjs'

export async function watch(p, switching) {
  switching.sent = []
  p.on('request', (req) => {
    const url = new URL(req.url())
    if (!url.pathname.includes('/threads/')) return
    const part = url.pathname.split('/').at(-1)
    if (['control', 'settings', 'collaboration', 'transcript'].includes(part))
      switching.sent.push([req.method(), part, url.searchParams.get('epoch')])
  })
}
export async function composer(mode, switching, input, writes, n) {
  const id = ['W19-321', 'W19-325', 'W19-319', 'W19-323', 'W19-318', 'W19-322'][n]
  const entering = n % 2 === 0
  const record = switching.writes[n]
  check(
    id,
    [
      await mode.isChecked(),
      switching.writes.length,
      record.collaborationMode,
      record.expectedModeRevision,
      await input.inputValue(),
      writes,
    ],
    [
      entering,
      n + 1,
      entering ? 'plan' : 'default',
      (n ? String(n) : 'a').repeat(32),
      '讨论时保留我的输入',
      [],
    ],
  )
}
export async function operations({ writes, sent, checks }) {
  const unchanged = 'W19-333',
    verify = 'W19-332',
    fresh = 'W19-331',
    only = 'W19-336'
  check(
    unchanged,
    [
      new Set(writes.map((w) => w.operationId)).size,
      writes.every(
        (w) =>
          w.operationId && w.connectionEpoch === 'east-epoch' && !('model' in w) && !('reasoningEffort' in w),
      ),
    ],
    [6, true],
  )
  check(
    verify,
    [checks, sent.filter(([, name]) => name === 'collaboration')],
    [6, Array.from({ length: 6 }, () => ['GET', 'collaboration', 'east-epoch'])],
  )
  const mutations = sent.flatMap(([method, name], i) =>
    method === 'PATCH' && name === 'settings' ? [i] : [],
  )
  check(
    fresh,
    [
      mutations.length,
      mutations.every((index, i) => {
        const before = sent.slice(i ? mutations[i - 1] + 1 : 0, index)
        return (
          before.some(([method, name]) => method === 'GET' && name === 'control') &&
          before.some(([method, name]) => method === 'GET' && name === 'collaboration')
        )
      }),
    ],
    [6, true],
  )
  check(
    only,
    [sent.at(-1)?.slice(0, 2), sent.filter(([, name]) => name === 'transcript')],
    [['GET', 'control'], []],
  )
}
export async function conflict(p, switching) {
  const id = 'W19-331'
  check(
    id,
    [
      switching.checks,
      switching.writes,
      await p
        .getByText(/会话模式已变化/)
        .first()
        .isVisible(),
    ],
    [1, [], true],
  )
}
export async function locked(p, mode, switching) {
  const id = 'W19-326'
  await mode.evaluate((el) => el.click())
  check(
    id,
    [
      await mode.isDisabled(),
      await p.locator('.plan-mode').innerText(),
      switching.writes.length,
      await p.locator('.mode-note').count(),
    ],
    [true, '切换中…', 1, 0],
  )
}
export async function retired(p, result) {
  const notice = 'W19-329',
    abort = 'W19-330'
  check(notice, [result.note.includes('Plan'), result.reset, result.final], [true, '', ''])
  const observed = await p.evaluate(async () => {
    const { usePlanMode } = await import('/src/application/commands/usePlanMode.ts')
    const { ref, createApp, h, nextTick } = window.Vue
    const selected = ref({ target: 'east', threadId: 'one', epoch: 'east-epoch' })
    const control = ref({
      thread: { modeRevision: 'a'.repeat(32), status: 'idle', flags: [], collaborationMode: 'default' },
    })
    let state, signal, finish
    const app = createApp({
      setup() {
        state = usePlanMode(
          {
            control,
            canSettings: ref(true),
            submit: (_a, _b, s) => {
              signal = s
              return new Promise((r) => (finish = r))
            },
          },
          selected,
          () => true,
        )
        return () => h('div')
      },
    })
    app.mount('#app')
    const pending = state.control.value.toggle()
    const was = signal.aborted
    selected.value = { target: 'east', threadId: 'two', epoch: 'east-epoch' }
    const cancelled = signal.aborted
    finish(true)
    await pending
    await nextTick()
    const value = [was, cancelled, state.notice.value, state.control.value.changing]
    app.unmount()
    return value
  })
  check(abort, observed, [false, true, '', false])
}
export async function layout(panel, sender) {
  const id = 'W19-517'
  const row = await panel
    .locator('.plan-row button')
    .evaluateAll((els) =>
      els.map((el) => [
        el.className.split(' ').find((k) => k.startsWith('plan-')),
        el.offsetTop,
        el.offsetWidth,
      ]),
    )
  check(
    id,
    [
      row.map((r) => r[0]),
      new Set(row.map((r) => r[1])).size,
      Math.max(...row.map((r) => r[2])) - Math.min(...row.map((r) => r[2])) <= 1,
      await sender.isChecked(),
    ],
    [['plan-mode', 'plan-request', 'plan-goal'], 1, true, false],
  )
}
export async function gesture(panel, touch, last, on, sender, switches, before, revision) {
  const id = touch
    ? on
      ? 'W19-524'
      : 'W19-529'
    : last
      ? on
        ? 'W19-526'
        : 'W19-531'
      : on
        ? 'W19-522'
        : 'W19-527'
  check(
    id,
    [
      switches.slice(before),
      await panel.locator('button.plan-mode').innerText(),
      await sender.isChecked(),
      await panel.locator('button.plan-mode').isEnabled(),
    ],
    [[['PATCH', on ? 'plan' : 'default', revision]], on ? '关闭 Plan' : '开启 Plan', on, true],
  )
}
export async function enter(p, panel, sender, switches, touch, input) {
  if (touch) return
  const locked = 'W19-532'
  const toggle = panel.locator('button.plan-mode')
  for (const [on, id] of [
    [true, 'W19-779'],
    [false, 'W19-780'],
  ]) {
    const gate = Promise.withResolvers()
    await p.route(
      '**/threads/shared/settings',
      async (route) => {
        await gate.promise
        await route.fallback()
      },
      { times: 1 },
    )
    const before = switches.length
    try {
      await toggle.press('Enter')
      await panel.getByText('切换中…', { exact: true }).waitFor()
      check(
        locked,
        [
          await sender.isDisabled(),
          await toggle.isDisabled(),
          await panel.locator('.plan-request').isDisabled(),
          switches.length,
        ],
        [true, true, true, before],
      )
    } finally {
      gate.resolve()
    }
    await panel.getByRole('button', { name: on ? '关闭 Plan' : '开启 Plan', exact: true }).waitFor()
    await panel.locator('button.plan-mode:enabled').waitFor()
    check(
      id,
      [switches.slice(before), await sender.isChecked(), await input.inputValue()],
      [[['PATCH', on ? 'plan' : 'default', String(before).repeat(32)]], on, '仍待确认的聊天内容'],
    )
  }
}
export async function stale(writes) {
  const id = 'W19-533'
  check(
    id,
    [writes.length, writes.at(0), writes.some(([thread]) => thread === 'first')],
    [1, ['next', 'plan'], false],
  )
}
export async function unknown(p, toggle) {
  const id = 'W19-519'
  check(
    id,
    [
      await p.evaluate(() => window.props.thread.collaborationMode),
      await toggle.innerText(),
      await toggle.getAttribute('title'),
      await toggle.isEnabled(),
    ],
    [null, '开启 Plan', '只讨论方案，不执行任务', true],
  )
}
export async function disabled(toggle) {
  const id = 'W19-536'
  check(id, [await toggle.isDisabled(), await toggle.innerText()], [true, '关闭 Plan'])
}
export async function applying(panel, toggle) {
  const id = 'W19-540'
  check(id, [await toggle.isDisabled(), await panel.locator('.plan-request').isDisabled()], [true, true])
}
export async function checkbox(p, bar, input, switches, writes) {
  const id = 'W19-320'
  const control = bar.getByRole('checkbox', { name: 'Plan 模式' })
  await control.tap()
  await bar.locator('input:enabled:checked').waitFor()
  check(
    id,
    [await control.isChecked(), switches.slice(2), await input.inputValue(), writes],
    [true, [['PATCH', 'plan', '2'.repeat(32)]], '还没有发送', []],
  )
}
