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
