import { assert, component, test } from './harness.mjs'

test('W17 预检取消旧读取，逐种阻塞状态均不派发，设备操作已满时保留失败气泡', async (t) => {
  const p = await component(t)
  const rows = await p.evaluate(async () => {
    const { useCommands } = await import('/src/workspace/commandStore.ts')
    const { useOutgoingMessages } = await import('/src/workspace/outgoingMessages.ts')
    const { operationStorageKey } = await import('/src/browserStorage.ts')
    const owner = { principalId: 'fixture', workspaceId: 'sample', deviceId: 'browser' }
    const scope = { target: 'demo', threadId: 'thread', epoch: 'current' }
    const selected = Vue.ref(scope)
    const archived = Vue.ref(false)
    const storage = operationStorageKey(owner, 'command')
    const base = {
      permitted: true,
      operations: [],
      targetRevision: 3,
      thread: { attached: true, canSend: true, status: 'active', activeTurnId: 'turn' },
    }
    const checks = [
      ['目标配置修订', { targetRevision: 4 }],
      ['待办不确定', { thread: { ...base.thread, pendingUncertain: true } }],
      ['会话已脱离', { thread: { ...base.thread, attached: false } }],
      ['其他写入', { operations: [{ id: 'peer', action: 'goal', state: 'submitting' }] }],
      [
        '另一设备等待消息',
        { operations: [{ id: 'peer', action: 'message', state: 'awaiting_confirmation' }] },
      ],
      ['设备操作已满', {}],
    ]
    const rows = []
    for (const [reason, change] of checks) {
      const full = reason === '设备操作已满'
      sessionStorage.removeItem(storage)
      if (full)
        sessionStorage.setItem(
          storage,
          JSON.stringify(
            Array.from({ length: 100 }, (_, n) => ({ id: String(n), target: 'demo', threadId: 'elsewhere' })),
          ),
        )
      let commands, messages
      const reads = []
      const writes = []
      const stale = Promise.withResolvers()
      const app = Vue.createApp({
        setup() {
          const adapter = {
            readCommandControl: (_, signal) => {
              reads.push(signal)
              return reads.length === 1 ? stale.promise : Promise.resolve({ ...base, ...change })
            },
            submitCommand: async (_, command) => {
              writes.push(command)
              throw Error('不应派发')
            },
          }
          commands = useCommands(
            adapter,
            owner,
            selected,
            archived,
            () => true,
            () => true,
            () => {},
            () => {},
          )
          messages = useOutgoingMessages(
            {
              selected,
              transcript: Vue.ref({ turns: [] }),
              historyRead: Vue.ref(true),
              chat: Vue.ref(null),
              inputVerified: Vue.ref(true),
            },
            archived,
          )
          return () => Vue.h('div')
        },
      })
      app.mount('#app')
      commands.control.value = base
      const message = { kind: 'message', text: '未提交', expectedTurnId: 'turn' }
      const preview = messages.previewMessage(scope, message.text, { textOnly: true, message })
      const old = full ? null : commands.refresh()
      const fresh = commands.submit(message, preview)
      const atSubmit = [
        reads.length,
        reads[0]?.aborted ?? false,
        commands.sendingMessage.value,
        commands.busy.value,
      ]
      stale.resolve(base)
      await Promise.all([old, fresh])
      await Vue.nextTick()
      const first = messages.visibleOutgoing.value[0]
      rows.push([
        reason,
        atSubmit,
        commands.error.value,
        writes.length,
        first.state,
        first.text,
        first.operationId ?? null,
      ])
      app.unmount()
    }
    return rows
  })
  const failures = rows.slice(0, -1)
  // CHECK proof-mid-send-abort
  assert.deepEqual(
    failures.map((row) => row[1]),
    Array(5).fill([2, true, true, true]),
  )
  // CHECK proof-mid-send-blocked
  assert.deepEqual(
    failures.map(([reason, , message, ...status]) => [reason, message, ...status]),
    [
      ['目标配置修订', '连接或会话状态已变化，请重新操作。', 0, 'rejected', '未提交', null],
      ...['待办不确定', '会话已脱离', '其他写入', '另一设备等待消息'].map((reason) => [
        reason,
        '会话状态已变化，请刷新后重新操作。',
        0,
        'rejected',
        '未提交',
        null,
      ]),
    ],
  )
  // CHECK proof-mid-send-overflow
  assert.deepEqual(rows.at(-1), [
    '设备操作已满',
    [0, false, false, false],
    '待核对操作过多。',
    0,
    'rejected',
    '未提交',
    null,
  ])
})

test('W17 操作编号大小写和连字符归一，只在原生位置与操作双方仍匹配时保留图片', async (t) => {
  const p = await component(t)
  const result = await p.evaluate(async () => {
    const { useOutgoingMessages } = await import('/src/workspace/outgoingMessages.ts')
    const scope = { target: 'example', epoch: 'one', threadId: 'thread' }
    const operation = 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee'
    const compact = operation.replaceAll('-', '').toUpperCase()
    const changes = []
    for (const change of ['其他操作占用', '移至新位置', '无编号', '离开窗口', '原位']) {
      const reader = {
        selected: Vue.ref(scope),
        transcript: Vue.ref({ turns: [] }),
        historyRead: Vue.ref(true),
        inputVerified: Vue.ref(true),
        chat: Vue.ref(null),
      }
      const owner = Vue.effectScope()
      const m = owner.run(() => useOutgoingMessages(reader, Vue.ref(false)))
      const message = { kind: 'message', text: '含图片', images: ['合成图'], expectedTurnId: null }
      m.previewMessage(scope, message.text, { message, textOnly: false }).submitted(operation)
      m.updateMessage({ id: compact, state: 'awaiting_confirmation' }, scope)
      const state = m.visibleOutgoing.value[0].state
      const row = {
        type: 'userMessage',
        text: '含图片\n[image]',
        imageLines: [1],
        id: 'one',
        clientId: compact,
      }
      const publish = async (items) => {
        reader.transcript.value = { turns: [{ id: 'turn', items }] }
        await Vue.nextTick()
      }
      const view = () =>
        m.visibleBubbles.value.map((item) => [
          JSON.parse(item.provisionalEcho),
          item.images?.length ?? 0,
          !!item.releaseImages,
        ])
      await publish([row])
      const bound = view()
      if (change === '其他操作占用') await publish([{ ...row, clientId: 'another' }])
      if (change === '移至新位置') await publish([{ ...row, id: 'two' }])
      if (change === '无编号') await publish([{ ...row, clientId: undefined }])
      if (change === '离开窗口') await publish([])
      if (change === '原位') await publish([{ ...row, clientId: operation }])
      changes.push([change, state, bound, view()])
      owner.stop()
    }
    return changes
  })
  const initial = [[['turn', 'one'], 1, true]]
  // CHECK proof-mid-operation-equivalent
  assert.ok(result.every((row) => row[1] === 'awaiting_confirmation'))
  for (const row of result) assert.deepEqual(row[2], initial)
  // CHECK proof-mid-binding-release
  assert.deepEqual(
    result.map(([reason, , , after]) => [reason, after]),
    [
      ['其他操作占用', []],
      ['移至新位置', [[['turn', 'two'], 0, false]]],
      ['无编号', [[['turn', 'one'], 0, false]]],
      ['离开窗口', []],
      ['原位', initial],
    ],
  )
})
