import assert from 'node:assert/strict'
import { test } from 'node:test'
import { component } from '../fixtures/component.mjs'
import { panel } from './panel.mjs'

async function pendingRequest(t) {
  const page = await panel(t)
  await page.evaluate(async () => {
    const { props, update, resolve, writes } = task
    props.requestPlan = (scope, text, signal, kind) =>
      new Promise((done, reject) => {
        task.complete = done
        task.rejectPlan = reject
        task.signal = signal
        writes.push({ scope, text, kind })
      })
    await update({ collaborationMode: 'plan', modeRevision: 'initial', proposalRevision: 'draft-a' })
    await resolve(task.reads.length - 1, {})
  })
  return page
}

test('W19-533/330/341 an old Plan toggle cannot survive returning to the same target or unmount', async (t) => {
  const page = await component(t)
  const result = await page.evaluate(async () => {
    const { usePlanMode } = await import('/src/application/commands/usePlanMode.ts')
    const { createApp, h, ref, nextTick } = window.Vue
    const scope = { target: 'alpha', epoch: 'first', threadId: 'task' }
    const selected = ref(scope)
    const writes = []
    const ready = (context) => context.threadId === selected.value.threadId
    const commands = {
      control: ref({
        thread: { modeRevision: 'first', status: 'idle', flags: [], collaborationMode: 'default' },
      }),
      canSettings: ref(true),
      async submit(body) {
        writes.push(body)
        return false
      },
    }
    let controller
    const app = createApp({
      setup() {
        controller = usePlanMode(commands, selected, ready)
        return () => h('main')
      },
    })
    app.mount('#app')
    const original = controller.control.value
    selected.value = { ...scope, threadId: 'second' }
    selected.value = { ...scope }
    original.toggle()
    await nextTick()
    const old = writes.length
    const current = controller.control.value
    current.toggle()
    await nextTick()
    const fresh = writes.length
    app.unmount()
    current.toggle()
    await nextTick()
    return { old, fresh, writes }
  })
  assert.equal(result.old, 0)
  assert.equal(result.fresh, 1)
  assert.deepEqual(result.writes, [
    { kind: 'settings', collaborationMode: 'plan', expectedModeRevision: 'first' },
  ])
})

test('W19-356/358/772/777 clarification ends before the request completes without locking generation', async (t) => {
  const page = await pendingRequest(t)
  const button = page.getByRole('button', { name: '生成方案', exact: true })
  assert.equal(await page.getByRole('button', { name: '生成计划', exact: true }).count(), 0)
  await button.click()
  await page.evaluate(async () => {
    await task.update({ activeTurnId: 'clarify', status: 'active' })
    await task.update({ activeTurnId: null, status: 'idle' })
    task.complete('')
    await window.Vue.nextTick()
  })
  assert.equal(await button.isEnabled(), true)
  assert.equal(await page.getByText('已发送，等待 Codex 回复').count(), 0)
  const sent = await page.evaluate(() => task.writes)
  assert.equal(sent.length, 1)
  assert.equal(sent[0].kind, 'proposal')
  assert.match(sent[0].text, /生成方案/)
  assert.match(sent[0].text, /只讨论，不执行任务或修改文件。/)
})

test('W19-358/777 an idle readback needs both a new input and a new reply after a confirmed start', async (t) => {
  const page = await pendingRequest(t)
  const button = page.locator('.plan-request')
  await page.evaluate(async () => {
    const { props } = task
    task.checked = async (input, lastAgentVersion) => {
      props.mode.display = { ...props.thread, lastAgentVersion }
      props.mode.idleInput = input
      await window.Vue.nextTick()
    }
    await task.checked('previous', 'earlier')
  })
  await button.click()
  await page.evaluate(async () => {
    await task.checked(undefined, 'earlier')
    await task.update({ lastAgentVersion: 'catalog-only' })
    task.complete('')
    await window.Vue.nextTick()
  })
  const waiting = page.getByText('已发送，等待 Codex 回复')
  for (const [input, reply] of [
    ['previous', 'later'],
    ['current', 'earlier'],
    ['current', null],
  ]) {
    await page.evaluate(([input, reply]) => task.checked(input, reply), [input, reply])
    assert.equal(await waiting.isVisible(), true)
    assert.equal(await button.isDisabled(), true)
  }
  await page.evaluate(() => task.checked('current', 'later'))
  assert.equal(await waiting.count(), 0)
  assert.equal(await button.isEnabled(), true)
  assert.equal(await page.evaluate(() => task.writes.length), 1)
})

test('W19-347/355/536/772 a readonly plan cannot submit even with a stale request callback', async (t) => {
  const page = await pendingRequest(t)
  await page.evaluate(async () => {
    task.props.writable = () => false
    await window.Vue.nextTick()
    document.querySelector('.plan-request').click()
  })
  assert.equal(await page.locator('.plan-request').isDisabled(), true)
  assert.equal(await page.locator('.plan-controls .plan-mode').isDisabled(), true)
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-355/357/358/359/763/765 double activation is single-send and failed requests can be explicitly retried', async (t) => {
  const page = await pendingRequest(t)
  await page.evaluate(() => {
    const button = document.querySelector('.plan-request')
    button.click()
    button.click()
  })
  assert.equal(await page.evaluate(() => task.writes.length), 1)
  await page.evaluate(async () => {
    task.complete('未核实，等待检查')
    await window.Vue.nextTick()
    await task.update({ collaborationMode: 'default' })
  })
  assert.ok(await page.getByText('未核实，等待检查', { exact: true }).isVisible())
  assert.equal(await page.evaluate(() => task.writes.length), 1)
  await page.locator('.plan-request').click()
  const result = await page.evaluate(async () => {
    task.app.unmount()
    task.complete('')
    await window.Vue.nextTick()
    return [task.writes.map((item) => item.kind), task.signal.aborted]
  })
  assert.deepEqual(result, [['proposal', 'steps'], true])
})

test('W19-134/138/139/140/171/172 opening a preview cannot create a goal or dispatch a turn', async (t) => {
  const page = await panel(t)
  const proposal = { revision: 'proposal', text: '只包含合成目标' }
  await page.evaluate(async (proposal) => {
    await task.update({ collaborationMode: 'plan', proposalRevision: proposal.revision })
    await task.resolve(1, { proposal })
  }, proposal)
  await page.getByRole('button', { name: '创建目标', exact: true }).click()
  await page.evaluate(() => task.resolve(2, { hasGoals: true, creationModes: true }))
  assert.equal(await page.getByRole('textbox', { name: '目标内容' }).inputValue(), proposal.text)
  await page.getByRole('button', { name: '返回工作计划' }).click()
  for (const [index, override] of [{ truncated: true }, { text: ' ' }, { revision: 'old' }, {}].entries()) {
    if (index) await page.getByRole('button', { name: '刷新', exact: true }).click()
    await page.evaluate(({ index, proposal }) => task.resolve(3 + index, { proposal }), {
      index,
      proposal: { ...proposal, ...override },
    })
    assert.equal(
      await page.getByRole('button', { name: '创建目标', exact: true }).count(),
      index === 3 ? 1 : 0,
    )
  }
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-773/775/776/778 revise a proposal exactly once and wait only for its own revision', async (t) => {
  const page = await pendingRequest(t)
  const proposal = { text: '合成方案草稿', revision: 'draft-a' }
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await page.evaluate((proposal) => task.resolve(2, { proposal }), proposal)
  const action = page.getByRole('button', { name: '更新方案', exact: true })
  assert.equal(await page.getByRole('button', { name: '更新计划', exact: true }).count(), 0)
  await action.click()
  await page.evaluate(async (proposal) => {
    task.complete('')
    await window.Vue.nextTick()
    await task.update({ planRevision: 1 })
    await task.resolve(3, { proposal })
  }, proposal)
  assert.ok(await action.isDisabled())
  assert.equal(await page.getByText('已发送，等待 Codex 回复', { exact: true }).count(), 1)
  const sent = await page.evaluate(() => task.writes)
  assert.equal(sent.length, 1)
  assert.equal(sent[0].kind, 'proposal')
  assert.match(sent[0].text, /修订方案/)
  assert.match(sent[0].text, /只讨论，不执行任务或修改文件。/)
  await page.evaluate(async (proposal) => {
    await task.update({ proposalRevision: 'draft-b' })
    await task.resolve(4, { proposal: { ...proposal, revision: 'draft-b' } })
  }, proposal)
  assert.ok(await action.isEnabled())
  assert.equal(await page.evaluate(() => task.writes.length), 1)
})

test('W19-357/358/772 rejected request retains a safe result and never automatically dispatches again', async (t) => {
  const page = await pendingRequest(t)
  await page.locator('.plan-request').click()
  await page.evaluate(async () => {
    task.rejectPlan(new Error('fixture-only'))
    await window.Vue.nextTick()
    await task.update({ collaborationMode: 'default' })
  })
  assert.ok(await page.getByText('请核对发送结果。', { exact: true }).isVisible())
  assert.ok(await page.locator('.plan-request').isEnabled())
  assert.equal(await page.evaluate(() => task.writes.length), 1)
})

test('W19-356/358 rechecking a submitted plan request cannot release it against a stale row', async (t) => {
  const page = await pendingRequest(t)
  await page.evaluate(async () => {
    await task.update({ collaborationMode: 'default', planRevision: 7 })
    await task.resolve(task.reads.length - 1, {})
  })
  const request = page.locator('.plan-request')
  const mode = page.locator('.plan-controls button.plan-mode')
  await request.click()
  await page.evaluate(async () => {
    const { props, complete } = task
    const verified = props.thread
    task.restore = () => {
      props.mode.verifying = false
      props.mode.display = undefined
      props.thread = { ...verified, activeTurnId: 'fresh', status: 'active' }
    }
    props.mode.verifying = true
    props.mode.display = verified
    props.mode.enabled = false
    props.thread = { ...verified, collaborationMode: 'plan' }
    complete('')
    await window.Vue.nextTick()
  })
  const before = [await mode.innerText(), await request.isDisabled()]
  await page.evaluate(() => task.restore())
  assert.equal(await request.isDisabled(), true)
  const waiting = page.getByText('已发送，等待 Codex 上报阶段清单。', { exact: true })
  assert.equal(await waiting.count(), 1)
  assert.deepEqual(before, ['开启 Plan', true])
  const reads = await page.evaluate(() => task.reads.length)
  await page.evaluate(() => task.update({ activeTurnId: null, status: 'idle' }))
  assert.equal(await page.evaluate(() => task.reads.length), reads + 1)
  assert.equal(await request.isDisabled(), true)
  await page.evaluate((index) => task.resolve(index, {}), reads)
  assert.equal(await request.isEnabled(), true)
  assert.equal(await waiting.count(), 0)
  assert.equal(await page.getByText(/本轮已结束，未收到新的阶段清单/).count(), 1)
  assert.equal(await page.getByText('已发送，等待 Codex 回复').count(), 0)
  assert.deepEqual(await page.evaluate(() => task.writes.map((item) => item.kind)), ['steps'])
})

test('W19-330/356/535 a pending readback holds only the same selection and never grants settings', async (t) => {
  const page = await component(t)
  const result = await page.evaluate(async () => {
    const { usePlanMode } = await import('/src/application/commands/usePlanMode.ts')
    const { createApp, h, ref } = window.Vue
    const selected = ref({ target: 'east', threadId: 'same', epoch: 'current' })
    const checking = ref(false)
    const canSettings = ref(true)
    const control = ref({
      thread: { collaborationMode: 'default', modeRevision: 'known', status: 'idle', flags: [] },
    })
    const writes = []
    let mode
    const app = createApp({
      setup() {
        mode = usePlanMode(
          { control, checking, canSettings, submit: async (body) => writes.push(body) },
          selected,
          () => true,
        )
        return () => h('main')
      },
    })
    app.mount('#app')
    const state = () => [mode.control.value.display?.modeRevision ?? null, mode.control.value.enabled]
    const before = state()
    control.value = null
    checking.value = true
    const pending = state()
    mode.control.value.toggle()
    selected.value = { ...selected.value, target: 'west' }
    const other = state()
    selected.value = { ...selected.value, target: 'east' }
    const returned = state()
    control.value = { thread: { modeRevision: 'new', status: 'idle', flags: [] } }
    const after = state()
    control.value = null
    checking.value = false
    const failed = state()
    app.unmount()
    return [before, pending, other, returned, after, failed, writes]
  })
  assert.deepEqual(result, [
    ['known', true],
    ['known', false],
    [null, false],
    [null, false],
    ['new', true],
    [null, false],
    [],
  ])
})

test('W19-105/108/358/778 a current report can precede the send receipt, unrelated snapshots cannot release it', async (t) => {
  const page = await pendingRequest(t)
  const steps = [{ step: '核对同轮回执', status: 'completed' }]
  await page.evaluate(async (steps) => {
    await task.update({
      collaborationMode: 'default',
      activeTurnId: 'now',
      status: 'active',
      planReportId: 'a',
    })
    await task.resolve(task.reads.length - 1, { planReportId: 'a', plan: { turnId: 'now', steps } })
  }, steps)
  const update = page.getByRole('button', { name: '更新计划', exact: true })
  await update.click()
  await page.evaluate(async (steps) => {
    const before = task.reads.length
    await task.update({ proposalRevision: 'new', planRevision: 5, planReportId: 'b' })
    if (task.reads.length !== before + 1) throw new Error('Expected one detail read')
    await task.resolve(before, { planReportId: 'b', plan: { turnId: 'now', steps } })
    task.complete('')
    await window.Vue.nextTick()
  }, steps)
  await page.getByText('已收到本轮清单，阶段和进度未变。').waitFor()
  assert.ok(await update.isEnabled())
  await update.click()
  await page.evaluate(async () => {
    task.complete('')
    await window.Vue.nextTick()
  })
  const waiting = page.getByText('已发送，等待 Codex 上报阶段清单。')
  for (const data of [
    { planReportId: 'b', plan: { turnId: 'now', steps } },
    { planReportId: 'c', lastPlan: { turnId: 'now', steps } },
    { planReportId: 'd', plan: { turnId: 'other', steps } },
    { planReportId: 'e', plan: { turnId: 'now', steps: [] } },
  ]) {
    await page.evaluate(async (data) => {
      const before = task.reads.length
      await task.update({ planRevision: before + 10, planReportId: data.planReportId })
      await task.resolve(before, data)
    }, data)
    assert.ok(await waiting.isVisible())
    assert.ok(await page.locator('.plan-request').isDisabled())
  }
  assert.deepEqual(await page.evaluate(() => task.writes.map((w) => w.kind)), ['steps', 'steps'])
})

test('W19-347/774 a running discussion explains why it cannot submit a proposal', async (t) => {
  const page = await pendingRequest(t)
  await page.evaluate(async () => {
    const { planRequestKind } = await import('/src/domain/planRequest.ts')
    await task.update({ status: 'active', activeTurnId: 'running' })
    const kind = planRequestKind({ inputVersion: 'current', thread: task.props.thread })
    if (!kind) task.props.requestPlan = undefined
  })
  const request = page.getByRole('button', { name: '生成方案', exact: true })
  const message = page.getByText('本轮结束后可请求方案', { exact: true })
  assert.ok(await request.isDisabled())
  assert.ok(await message.isVisible())
  await request.evaluate((button) => button.click())
  await page.evaluate(() => (task.props.mode.changing = true))
  assert.equal(await message.count(), 0)
  await page.evaluate(async () => {
    task.props.mode.changing = false
    await task.update({ collaborationMode: 'default', pendingCount: 1 })
  })
  assert.equal(await message.count(), 0)
  assert.ok(await page.getByText('请核对会话模式、待办和权限', { exact: true }).isVisible())
  assert.ok(await page.getByRole('button', { name: '生成计划', exact: true }).isDisabled())
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-105/106/107/778 isolated proposal changes cannot satisfy or overwrite a progress request', async (t) => {
  const page = await pendingRequest(t)
  await page.evaluate(async () => {
    const { reads, update, resolve } = task
    const plan = { turnId: 'current', steps: [{ step: '已核验步骤', status: 'inProgress' }] }
    task.snapshot = { planReportId: 'original', plan }
    await update({
      collaborationMode: 'default',
      activeTurnId: 'current',
      status: 'active',
      planReportId: 'original',
    })
    await resolve(reads.length - 1, task.snapshot)
    task.change = async (fields) => {
      const count = reads.length
      await update(fields)
      return reads.slice(count).map((r) => r.section)
    }
  })
  const request = page.getByRole('button', { name: '更新计划', exact: true })
  await request.click()
  await page.evaluate(() => task.complete(''))
  const waiting = page.getByText('已发送，等待 Codex 上报阶段清单。', { exact: true })
  await waiting.waitFor()
  const change = (fields) => page.evaluate((fields) => task.change(fields), fields)
  assert.deepEqual(await change({ proposalRevision: 'another' }), ['plan'])
  assert.deepEqual(await change({ proposalPending: true }), ['plan'])
  assert.equal(await page.evaluate(() => task.reads.at(-2).signal.aborted), true)
  await page.evaluate(async () => {
    const { reads, resolve, snapshot } = task
    await resolve(reads.length - 1, { ...snapshot, proposalPending: true })
    await resolve(reads.length - 2, {
      planReportId: 'late',
      plan: { turnId: 'current', steps: [{ step: '已过期步骤', status: 'completed' }] },
    })
  })
  assert.ok(await waiting.isVisible())
  assert.ok(await request.isDisabled())
  assert.ok(await page.getByText('Codex 正在整理新方案…', { exact: true }).isVisible())
  assert.equal(await page.getByText('已过期步骤').count(), 0)
  assert.deepEqual(await change({ planReportId: 'new' }), ['plan'])
  await page.evaluate(() => task.resolve(task.reads.length - 1, { ...task.snapshot, planReportId: 'new' }))
  assert.ok(await page.getByText('已收到本轮清单，阶段和进度未变。', { exact: true }).isVisible())
  assert.ok(await request.isEnabled())
  assert.equal(await waiting.count(), 0)
  assert.deepEqual(await page.evaluate(() => task.writes.map((w) => w.kind)), ['steps'])
})

test('W19-355/671/796 the pending step request locks actions and swipes only until the receipt', async (t) => {
  const { swipe } = await import('../workspace/touch.mjs')
  const page = await pendingRequest(t)
  page.setDefaultTimeout(5000)
  await page.setViewportSize({ width: 390, height: 820 })
  await page.evaluate(async () => {
    task.backs = 0
    task.props.back = () => task.backs++
    await task.update({ collaborationMode: 'default' })
  })
  const request = page.getByRole('button', { name: '生成计划', exact: true })
  const toggle = page.locator('.plan-row button.plan-mode')
  const goal = page.locator('.plan-row button.plan-goal')
  const body = page.locator('.plan-window .dialog-body')
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  assert.ok(await page.getByText('正在处理…', { exact: true }).isVisible())
  assert.ok(await request.isDisabled())
  assert.equal(await page.getByText(/本轮结束后可请求方案|请核对会话模式、待办和权限/).count(), 0)
  await page.evaluate(() => task.resolve(task.reads.length - 1, {}))
  await request.click()
  await page.getByRole('button', { name: '正在发送…', exact: true }).waitFor()
  await swipe(body, 60, 176, 0, 'hold')
  assert.equal(await page.locator('[data-swipe=task]').count(), 0)
  assert.ok(await page.getByText('正在发送计划请求', { exact: true }).isVisible())
  assert.ok(await toggle.isDisabled())
  assert.ok(await goal.isDisabled())
  assert.ok(await page.locator('.plan-request').isDisabled())
  await body.evaluate((el) => el.dispatchEvent(new Event('touchcancel', { bubbles: true })))
  await page.evaluate(() => task.complete(''))
  await page.getByText('已发送，等待 Codex 上报阶段清单。', { exact: true }).waitFor()
  await swipe(body, 60, 176, 0, 'hold')
  assert.equal(await page.locator('[data-swipe=task]').count(), 1)
  assert.ok(await toggle.isEnabled())
  assert.ok(await request.isDisabled())
  await body.evaluate((el) => el.dispatchEvent(new Event('touchcancel', { bubbles: true })))
  assert.deepEqual(await page.evaluate(() => [task.backs, task.writes.map((item) => item.kind)]), [
    0,
    ['steps'],
  ])
})

test('W19-536/775 readonly Plan keeps the exit description and every unsafe control blocks a proposal', async (t) => {
  const page = await pendingRequest(t)
  const result = await page.evaluate(async () => {
    const { planRequestKind } = await import('/src/domain/planRequest.ts')
    const control = (change, inputVersion = 'initial') =>
      planRequestKind({ thread: { ...task.props.thread, ...change }, inputVersion }) ?? null
    task.props.writable = () => false
    return {
      ready: control({}),
      blocked: [
        control({}, null),
        control({ pendingCount: 1 }),
        control({ needsAttention: true }),
        control({ flags: ['review'] }),
        control({ modeRevision: null }),
        control({ proposalPending: true }),
      ],
    }
  })
  assert.deepEqual(result, { ready: 'proposal', blocked: [null, null, null, null, null, null] })
  const mode = page.getByRole('button', { name: '关闭 Plan', exact: true })
  assert.equal(await mode.getAttribute('title'), '退出方案讨论，切回普通模式')
  assert.ok(await mode.isDisabled())
  await mode.evaluate((button) => button.click())
  assert.deepEqual(await page.evaluate(() => task.writes), [])
})

test('W19-023/027 late plan mounting protects the editor and touch dragging belongs to the handle', async (t) => {
  const page = await component(t, { width: 1280, height: 800 }, { hasTouch: true })
  page.setDefaultTimeout(6000)
  const result = await page.evaluate(async () => {
    const { createApp, h, ref } = window.Vue
    const { default: PlanWindow } = await import('/src/features/tasks/PlanWindow.vue')
    const source = document.createElement('button')
    const editor = document.createElement('textarea')
    editor.value = '未发送草稿'
    document.body.append(source, editor)
    const positions = []
    for (const active of [editor, source]) {
      source.focus()
      active.focus()
      const style = ref({})
      const app = createApp({
        render: () =>
          h(
            PlanWindow,
            {
              label: '工作计划',
              returnTo: source,
              style: style.value,
              onPosition: (value) => (style.value = value),
            },
            () => [
              h('header', { class: 'dialog-header' }, [h('span', '工作计划'), h('button', '关闭')]),
              h('div', { class: 'dialog-body' }, '正文'),
            ],
          ),
      })
      app.mount('#app')
      positions.push(
        document.activeElement === (active === editor ? editor : document.querySelector('.plan-window')),
      )
      if (active === editor) app.unmount()
    }
    const cancelled = ['.dialog-header span', '.dialog-header button', '.dialog-body'].map((selector) => {
      const event = new Event('touchstart', { bubbles: true, cancelable: true })
      document.querySelector(selector).dispatchEvent(event)
      return event.defaultPrevented
    })
    return [
      positions,
      editor.value,
      cancelled,
      getComputedStyle(document.querySelector('.plan-grip')).touchAction,
    ]
  })
  assert.deepEqual(result, [[true, true], '未发送草稿', [true, false, false], 'none'])
  if (page.context().browser().browserType().name() === 'chromium') {
    await page.evaluate(() => {
      document.documentElement.style.overflow = 'auto'
      Object.assign(document.body.style, { overflow: 'visible', width: '200vw', height: '200vh' })
      window.scrollTo(40, 80)
    })
    assert.deepEqual(await page.evaluate(() => [scrollX, scrollY]), [40, 80])
    const dialog = page.locator('.plan-window')
    const before = await dialog.boundingBox()
    assert.equal(await page.evaluate(() => localStorage.getItem('rc.planSize')), null)
    const grip = await dialog.locator('.plan-grip').boundingBox()
    const x = grip.x + grip.width / 4
    const y = grip.y + (grip.height * 3) / 4
    const cdp = await page.context().newCDPSession(page)
    try {
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] })
      await cdp.send('Input.dispatchTouchEvent', {
        type: 'touchMove',
        touchPoints: [{ x: x - 62, y: y + 48 }],
      })
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
      await page.waitForFunction(() => localStorage.getItem('rc.planSize') !== null)
      const after = await dialog.boundingBox()
      assert.ok(after.width > before.width && after.height > before.height)
      assert.equal(after.x + after.width, before.x + before.width)
      assert.equal(after.y, before.y)
      assert.deepEqual(await page.evaluate(() => JSON.parse(localStorage.getItem('rc.planSize'))), [
        after.width,
        after.height,
      ])
      assert.deepEqual(await page.evaluate(() => [scrollX, scrollY]), [40, 80])
    } finally {
      await cdp.detach()
    }
  }
})
