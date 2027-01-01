import { assert, button, component, mount, patch, test } from './harness.mjs'
import { gone, workbench } from './workbench.mjs'

// Use the pinned reactive store, transcript helpers and a controlled synthetic page.
async function model(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    const { useOutgoingMessages } = await import('/src/workspace/outgoingMessages.ts')
    const { transcriptBlocks, withDeliveries } = await import('/src/transcript.ts')
    const { messageKey } = await import('/src/messageSearch.ts')
    window.model = (rows = [], options = {}) => {
      const scope = { target: 'unit-target', epoch: 'unit-epoch', threadId: 'unit-id' }
      const item = (id, extra = {}) => ({ type: 'userMessage', id, text: '相同', ...extra })
      const turn = (items, id = 'unit-turn') => ({ id, status: 'inProgress', items })
      const makePage = (items) => ({
        nextCursor: options.cursor || null,
        turns: items.length ? [turn(items)] : [],
      })
      const page = Vue.ref(makePage(rows))
      const verified = Vue.ref(true)
      const archived = Vue.ref(false)
      const selected = Vue.ref(scope)
      const state = useOutgoingMessages(
        {
          selected,
          transcript: page,
          chat: Vue.ref(null),
          inputVerified: verified,
          historyRead: Vue.ref(!options.unread),
        },
        archived,
      )
      const replace = async (turns) => {
        page.value = { turns }
        await Vue.nextTick()
      }
      const view = () =>
        withDeliveries(transcriptBlocks(page.value.turns), state.visibleBubbles.value, messageKey)
      const preview = (id, options = {}, text = '相同') => {
        const pending = state.previewMessage(scope, text, {
          textOnly: true,
          message: { kind: 'message', text },
          ...options,
        })
        pending.submitted(id)
        return pending
      }
      return { ...state, scope, item, turn, replace, view, verified, archived, selected, preview }
    }
  })
  return p
}

test('fallback matches a single new unclaimed text after the original tail only', async (t) => {
  const p = await model(t)
  const measures = await p.evaluate(async () => {
    const anchor = { type: 'agentMessage', text: '以前', id: 'anchor' }
    const result = []
    for (const signal of [
      'ok',
      'ambiguous',
      'old',
      'missing-tail',
      'wrong-turn',
      'wrong-client',
      'image',
      'file',
      'unknown',
      'not-read',
      'paged',
      'seen',
    ]) {
      const empty = ['not-read', 'paged', 'ok'].includes(signal)
      const m = model(empty ? [] : [{ id: 'old', type: 'userMessage', text: '相同' }, anchor], {
        unread: signal === 'not-read',
        cursor: signal === 'paged' ? 'more' : null,
      })
      m.preview('try', {
        textOnly: signal !== 'file',
        expectedTurnId: signal === 'wrong-turn' ? 'different' : undefined,
      })
      if (signal === 'unknown') m.updateMessage({ id: 'try', state: 'unknown' }, m.scope)
      let rows = [m.item('new')]
      if (signal === 'ambiguous') rows.push(m.item('other'))
      if (signal === 'image') rows[0].imageLines = [3]
      if (signal === 'wrong-client') rows[0].clientId = 'another'
      if (signal === 'seen') rows[0].id = 'old'
      if (!empty && signal !== 'missing-tail') signal === 'old' ? rows.push(anchor) : rows.unshift(anchor)
      await m.replace([m.turn(rows)])
      result.push([signal, m.visibleOutgoing.value[0].provisionalEcho ?? null])
    }
    return result
  })
  // CHECK delivery-match
  assert.deepEqual(
    measures.filter(([, key]) => key !== null),
    [['ok', JSON.stringify(['unit-turn', 'new'])]],
  )
  assert.equal(measures.length, 12)
})

test('a late precise echo corrects an early text match without dropping a peer message', async (t) => {
  const p = await model(t)
  const rows = await p.evaluate(async () => {
    const m = model()
    m.preview('mine')
    const peer = m.item('peer')
    await m.replace([m.turn([peer])])
    const read = () =>
      m.view().flatMap((r) => r.items.map((it) => [it.id, r.delivery?.id ?? null, r.delivery?.state ?? null]))
    const early = read()
    m.updateMessage({ id: 'mine', state: 'confirmed' }, m.scope)
    const confirmed = read()
    await m.replace([m.turn([peer, m.item('actual', { clientId: 'mine' })])])
    const exact = read()
    await m.replace([m.turn([peer])])
    return { early, confirmed, exact, pruned: m.visibleBubbles.value.length }
  })
  // CHECK delivery-correct
  assert.deepEqual(rows, {
    early: [['peer', 'preview-1', 'submitting']],
    confirmed: [['peer', 'preview-1', 'confirmed']],
    exact: [
      ['peer', null, null],
      ['actual', 'preview-1', 'confirmed'],
    ],
    pruned: 0,
  })
})

test('one native record cannot merge with multiple pending messages, and rejected rows stay in order', async (t) => {
  const p = await model(t)
  const result = await p.evaluate(async () => {
    const m = model()
    m.preview('first')
    m.preview('second')
    m.preview('third')
    m.updateMessage({ id: 'first', state: 'rejected' }, m.scope)
    const same = m.item('same')
    await m.replace([m.turn([same])])
    const matched = m.visibleOutgoing.value.map((row) => !!row.provisionalEcho)
    const begin = { type: 'agentMessage', text: '起点', id: 'begin' }
    const end = { type: 'agentMessage', text: '回答', id: 'end' }
    await m.replace([m.turn([begin, m.item('second-id', { clientId: 'second' }), end])])
    const order = m.view().flatMap((row) => row.items.map((item) => item.id))
    const remaining = m.visibleOutgoing.value.map((row) => [row.id, row.before, Array.from(row.baseline)])
    return { matched, order, remaining }
  })
  // CHECK delivery-order
  assert.deepEqual(result.matched, [false, true, false])
  assert.deepEqual(result.order, ['begin', 'preview-1', 'second-id', 'end', 'preview-3'])
  const key = JSON.stringify(['unit-turn', 'second-id'])
  assert.deepEqual(result.remaining, [
    ['preview-1', key, [key]],
    ['preview-3', undefined, [key]],
  ])
})

test('isolated preview retention, connection scope and distinct retry metadata', async (t) => {
  const p = await model(t)
  const state = await p.evaluate(async () => {
    const m = model()
    for (let i = 0; i < 101; i++) m.preview('test-' + i)
    const count = m.visibleOutgoing.value.length
    const first = m.visibleOutgoing.value[0]
    const id = first.id
    for (const key of ['threadId', 'epoch', 'target']) {
      m.updateMessage({ id: 'test-1', state: 'confirmed' }, { ...m.scope, [key]: 'other' })
    }
    const ignored = first.state
    m.verified.value = false
    const hidden = m.visibleOutgoing.value.length
    m.verified.value = true
    m.archived.value = true
    const archived = m.visibleOutgoing.value.length
    m.archived.value = false
    m.updateMessage({ id: 'test-1', state: 'unknown', reviewed: true }, m.scope)
    const reviewed = [first.state, first.reviewed]
    m.updateMessage({ id: 'test-1', state: 'rejected' }, m.scope)
    const retry = m.attempt(first)
    retry.submitted('fresh', 'new-turn')
    return {
      id,
      count,
      ignored,
      hidden,
      archived,
      reviewed,
      after: [first.id, first.operationId, first.expectedTurnId, first.state, first.reviewed],
    }
  })
  // CHECK delivery-limit
  assert.deepEqual(state, {
    id: 'preview-2',
    count: 100,
    ignored: 'submitting',
    hidden: 0,
    archived: 0,
    reviewed: ['unknown', true],
    after: ['preview-2', 'fresh', 'new-turn', 'submitting', false],
  })
})

test('image handover only with precise client ID, compatible count and a ten-image total budget', async (t) => {
  const p = await model(t)
  const result = await p.evaluate(async () => {
    const m = model()
    const rows = []
    const take = () => m.visibleBubbles.value.map((row) => row.images?.length || 0)
    for (const [name, count, echoes] of [
      ['six', 6, 6],
      ['five', 5, 5],
      ['wrong', 2, 1],
      ['one', 1, 1],
    ]) {
      const images = Array.from({ length: count }, (_, i) => name + '-synthetic-' + i)
      m.preview(name, { textOnly: false, message: { kind: 'message', images } })
      rows.push(m.item(name, { clientId: name, imageLines: Array.from({ length: echoes }, (_, i) => i) }))
      await m.replace([m.turn([...rows])])
    }
    const before = take()
    m.visibleBubbles.value[0].releaseImages()
    const released = take()
    await m.replace([m.turn(rows.map((row) => (row.id === 'five' ? { ...row, imageLines: [] } : row)))])
    const incompatible = take()
    m.selected.value = { ...m.scope, threadId: 'other' }
    return { before, released, incompatible, switched: take() }
  })
  // CHECK delivery-images
  assert.deepEqual(result, {
    before: [1, 0, 5, 0],
    released: [0, 0, 5, 0],
    incompatible: [0, 0, 0, 0],
    switched: [],
  })
})

test('non-message delivery states cannot expose a retry button', async (t) => {
  const p = await component(t)
  const item = { id: 'mock', type: 'userMessage', text: '模拟回答' }
  await mount(p, 'ChatItem.vue', { item, delivery: { ...item, state: 'queued' } })
  for (const [state, title, reviewed = false] of [
    ['queued', '已排队，等待发送'],
    ['submitting', '发送中'],
    ['awaiting_confirmation', '已提交，等待确认'],
    ['unknown', '发送结果待核对'],
    ['unknown', '已核对，发送结果仍未知', true],
    ['rejected', '发送失败'],
  ]) {
    await patch(p, { delivery: { ...item, state, reviewed } })
    // CHECK delivery-labels
    await p.getByRole('status', { name: title }).waitFor()
    assert.equal(await button(p, title).count(), 0)
  }
  await patch(p, { delivery: { ...item, state: 'confirmed' } })
  assert.equal(await p.locator('.message-delivery').count(), 0)
})

test('unresolved receipts progress from waiting to unknown, then reviewed, then final without a resend', () =>
  workbench(async ({ page: p, open, input, commandWrites, commandRecords }) => {
    await open()
    await p.route('**/targets/east/threads/shared/messages', async (route) => {
      const body = route.request().postDataJSON()
      const op = {
        targetId: 'east',
        threadId: 'shared',
        operationId: body.operationId,
        action: 'message',
        state: 'awaiting_confirmation',
        reviewed: false,
        updatedAt: 1,
      }
      commandRecords.push(op)
      commandWrites.push({ action: 'message', body })
      await route.fulfill({ json: op })
    })
    await input.fill('等待实测')
    await p.locator('button.send:enabled').click()
    // CHECK delivery-waiting
    await p.getByRole('status', { name: '已提交，等待确认' }).waitFor()
    assert.equal(await button(p, '重新发送').count(), 0)
    commandRecords.at(-1).state = 'unknown'
    const unknown = button(p, '发送结果待核对')
    await unknown.waitFor()
    commandRecords.at(-1).reviewed = true
    await unknown.press('Enter')
    const reviewed = button(p, '已核对，发送结果仍未知')
    // CHECK delivery-reviewed
    await reviewed.waitFor()
    assert.equal(await button(p, '发送失败').count(), 0)
    commandRecords.at(-1).state = 'confirmed'
    await reviewed.click()
    await gone(reviewed)
    assert.equal(commandWrites.length, 1)
    assert.equal(await button(p, '重新发送').count(), 0)
  }))

test('ordinary retry refused when the current scope is visible but no longer writable', () =>
  workbench(async ({ page: p, open, input, controls, commandWrites }) => {
    await open()
    controls.rejectNext = true
    await p.route('**/targets/east/threads/shared/messages', (route) => {
      controls.controlStatusOverride = { canSend: false }
      return route.fallback()
    })
    await input.fill('原消息')
    await p.locator('button.send:enabled').click()
    await button(p, '发送失败').click()
    await button(p, '重新发送').click()
    // CHECK delivery-retry-unavailable
    await p.getByText('当前会话暂时无法发送，请稍后重试。').waitFor()
    assert.equal(commandWrites.length, 1)
  }))

test('a refused step request must be made through Work plan again if input changed', () =>
  workbench(
    async ({ page: p, open, input, menu, controls, commandWrites }) => {
      await open()
      await input.fill('未发送草稿')
      await p.locator('button.send:enabled').waitFor()
      controls.rejectNext = true
      await p.route('**/targets/east/threads/shared/messages', (route) => {
        controls.controlStatusOverride = { serialMessages: true, inputVersion: 'b'.repeat(64) }
        return route.fallback()
      })
      await button(p, '当前会话更多操作').click()
      await button(menu, '工作计划').click()
      await Promise.all([
        p.waitForResponse('**/targets/east/threads/shared/messages'),
        button(p, '更新工作计划').click(),
      ])
      await button(p, '关闭工作计划').click()
      await p.locator('button.send:enabled').waitFor()
      await button(p, '发送失败').click()
      await button(p, '重新发送').click()
      // CHECK delivery-retry-plan
      await p.getByText('会话已变化，请从工作计划重新发起。').waitFor()
      assert.equal(commandWrites.length, 1)
      assert.equal(commandWrites.at(-1).body.followCurrent, undefined)
      assert.equal(await input.inputValue(), '未发送草稿')
    },
    {},
    async ({ a, page: p, controls }) => {
      controls.controlStatusOverride = { serialMessages: true, inputVersion: 'a'.repeat(64) }
      Object.assign(a, {
        collaborationMode: 'default',
        modeRevision: '1'.repeat(32),
        proposalRevision: null,
        proposalPending: false,
      })
      const scope = { targetId: 'east', epoch: 'east-epoch', threadId: 'shared' }
      await p.route('**/targets/east/threads/shared/details?*', (route) =>
        route.fulfill({ json: { ...scope, thread: a, proposal: null, goal: { goal: null } } }),
      )
      await p.route('**/targets/east/threads/shared/collaboration?*', (route) =>
        route.fulfill({ json: { ...scope, mode: 'default', revision: a.modeRevision, supported: true } }),
      )
    },
  ))

test('message and stop readiness matrix, operation budget, overlapping writes and preflight restrictions', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { useCommands } = await import('/src/workspace/commandStore.ts')
    const { operationStorageKey } = await import('/src/browserStorage.ts')
    const { ref, createApp, h } = Vue
    const scope = { target: 'demo', threadId: 'one', epoch: 'a' }
    const owner = { principalId: 'user', workspaceId: 'sample', deviceId: 'one' }
    const selected = ref(scope)
    const archived = ref(false)
    const writable = ref(true)
    const base = { attached: true, canSend: true, status: 'idle', activeTurnId: null }
    const active = { status: 'active', activeTurnId: 'turn' }
    const receipt = (state, action = 'message') => ({ id: 'other', state, action })
    const current = (thread = {}, more = {}) => ({
      permitted: true,
      operations: [],
      thread: { ...base, ...thread },
      ...more,
    })
    let commands
    let fresh = current()
    const log = []
    const mock = {
      readCommandControl: async () => fresh,
      submitCommand: async (scope, command, id) => {
        log.push(command)
        id('attempt')
        return { id: 'attempt', action: command.kind, state: 'confirmed' }
      },
    }
    const init = () => {
      const app = createApp({
        setup() {
          commands = useCommands(
            mock,
            owner,
            selected,
            archived,
            () => writable.value,
            () => true,
            () => {},
            () => {},
          )
          return () => h('div')
        },
      })
      app.mount('#app')
      return app
    }
    const app = init()
    const ready = (thread = {}, flags = {}) => {
      commands.control.value = current(thread, flags)
      return [commands.canSend.value, commands.canInterrupt.value]
    }
    const rows = [
      ready(),
      ready(active),
      ready({ status: 'active' }),
      ready({ status: 'systemError' }),
      ready({ ...active, status: 'systemError' }),
      ready({ needsAttention: true }),
      ready({ needsAttention: true, blockingAttention: false }),
      ready({ ...active, canSend: false }),
      ready({ ...active, pendingUncertain: true }),
      ready({ ...active, attached: false }),
      ready(active, { permitted: false }),
      ready(active, { serialMessages: true, operations: [receipt('submitting')] }),
      ready(active, { serialMessages: true, operations: [receipt('submitting', 'goal')] }),
      ready(active, { serialMessages: true, operations: [receipt('awaiting_confirmation')] }),
      ready(active, { serialMessages: true, operations: [receipt('unknown')] }),
      ready(active, { serialMessages: true, operations: [{ ...receipt('unknown'), reviewed: true }] }),
      ready(active, { serialMessages: false, operations: [receipt('submitting')] }),
    ]
    writable.value = false
    rows.push(ready(active))
    writable.value = true
    archived.value = true
    rows.push(ready(active))
    archived.value = false
    await Vue.nextTick()
    const failures = []
    for (const next of [
      current(active, { targetRevision: 3 }),
      current({ ...active, pendingUncertain: true }),
      current(active, { operations: [receipt('submitting')], serialMessages: true }),
      current({ ...active, attached: false }),
    ]) {
      commands.control.value = current(active)
      fresh = next
      await commands.submit(
        { kind: 'message', text: '模拟重发', expectedTurnId: 'turn' },
        { refused: () => failures.push(1) },
      )
    }
    app.unmount()
    sessionStorage.setItem(
      operationStorageKey(owner, 'command'),
      JSON.stringify(
        Array.from({ length: 100 }, (_, i) => ({ id: String(i), target: scope.target, threadId: 'another' })),
      ),
    )
    const full = init()
    const before = ready()
    await commands.submit(
      { kind: 'message', text: '不发出', expectedTurnId: null },
      { refused: () => failures.push(1) },
    )
    const error = commands.error.value
    full.unmount()
    return { rows, before, error, failures, log }
  })
  const both = [true, true],
    send = [true, false],
    stop = [false, true],
    none = [false, false]
  // CHECK delivery-readiness
  assert.deepEqual(result.rows, [
    send,
    both,
    none,
    send,
    none,
    none,
    send,
    stop,
    none,
    none,
    none,
    send,
    none,
    none,
    none,
    both,
    none,
    none,
    none,
  ])
  assert.deepEqual(result.before, send)
  // CHECK delivery-full
  assert.equal(result.error, '待核对操作过多。')
  assert.equal(result.failures.length, 5)
  assert.deepEqual(result.log, [])
})
