import { check } from './check.mjs'

// Run the real command preflight, journal, API serializer and receipt reader.
// All browser requests terminate inside this component fixture.
export async function commands(p) {
  const result = await p.evaluate(async () => {
    const { useCommands } = await import('/src/application/commands/index.ts')
    const { ApiV2Adapter } = await import('/src/adapters/v2/workspace.ts')
    const { operationStorageKey } = await import('/src/browserStorage.ts')
    const { bindSessionDevice, bindMutationReadiness } = await import('/src/adapters/http/client.ts')
    const { InteractionChanged } = await import('/src/domain/interactionWindows.ts')
    const { createApp, ref } = window.Vue
    const who = { principalId: 'fixture', workspaceId: 'demo', deviceId: 'synthetic' }
    const scope = { target: 'east', threadId: 't', epoch: 'e1' }
    const storage = operationStorageKey(who, 'command')
    const original = window.fetch
    const ids = new Set()
    const run = async (mode) => {
      const approval = {
        key: 'approval',
        method: 'item/commandExecution/requestApproval',
        options: ['accept', 'decline'],
        contextVersion: 'c'.repeat(64),
        submitted: false,
      }
      const { query } = window.make().data
      const item = ['choice', 'options', 'mixed'].includes(mode) ? approval : query
      const answer = { answers: { q: ['答复'] } }
      const decision =
        mode === 'dismiss'
          ? { dismiss: true }
          : mode === 'extra'
            ? { ...answer, dismiss: true }
            : mode === 'mixed'
              ? { ...answer, choice: 'decline' }
              : item === approval
                ? { choice: 'decline' }
                : answer
      const fresh = structuredClone(item)
      if (mode === 'options') fresh.options = ['accept']
      if (mode === 'version') fresh.contextVersion = 'd'.repeat(64)
      if (mode === 'queued') fresh.responseDisabled = true
      if (mode === 'expired') fresh.key = 'different'
      const calls = [],
        writes = [],
        events = []
      const adapter = new ApiV2Adapter()
      adapter.readInteractions = async (ref) => {
        calls.push(ref === scope)
        return {
          pending: [fresh],
          permitted: true,
          messagePermitted: true,
          attached: true,
          pendingUncertain: false,
          operations: [],
        }
      }
      adapter.readCommand = async () => {
        throw Error('no receipt retries in this fixture')
      }
      window.fetch = async (path, init) => {
        const { operationId, ...fields } = JSON.parse(init.body)
        const valid =
          typeof operationId === 'string' &&
          /^[a-f0-9]{32}$/i.test(operationId.replaceAll('-', '')) &&
          !ids.has(operationId)
        ids.add(operationId)
        writes.push([
          path === '/api/v2/targets/east/threads/t/interactions/' + item.key + '/responses',
          init.method,
          valid,
          fields,
        ])
        if (mode === 'conflict')
          return Response.json(
            {
              code: 'INTERACTION_CHANGED',
              phase: 'before_dispatch',
              nextAction: 'correct',
              detail: '请重新核对',
            },
            { status: 409 },
          )
        return Response.json({
          operationId,
          targetId: 'east',
          threadId: 't',
          action: 'interaction',
          state: 'confirmed',
          reviewed: false,
        })
      }
      if (mode === 'full') {
        const entries = Array.from({ length: 100 }, (_, i) => ({
          target: 'west',
          threadId: 'other',
          id: 'pending-' + i,
          action: 'interaction',
          epoch: 'w1',
        }))
        sessionStorage.setItem(storage, JSON.stringify(entries))
      }
      let commands
      const app = createApp({
        setup() {
          commands = useCommands(
            adapter,
            who,
            ref(null),
            ref(false),
            () => mode !== 'disabled',
            () => true,
            () => events.push('refresh'),
            (record) => events.push(record.state),
          )
          return () => null
        },
      })
      app.mount(document.createElement('div'))
      try {
        const status = await commands
          .respond(
            scope,
            item,
            decision,
            () => true,
            () => events.push('uncertain'),
          )
          .then(
            (record) => record.state,
            (error) => (error instanceof InteractionChanged ? 'changed' : 'blocked'),
          )
        return [calls, writes, status, events, commands.busy.value]
      } finally {
        app.unmount()
        sessionStorage.removeItem(storage)
      }
    }
    const result = {}
    try {
      bindSessionDevice('fixture', true)
      bindMutationReadiness(() => true)
      for (const mode of [
        'queued',
        'disabled',
        'full',
        'expired',
        'version',
        'options',
        'mixed',
        'extra',
        'choice',
        'answer',
        'dismiss',
        'conflict',
      ]) {
        result[mode] = await run(mode)
      }
      return result
    } finally {
      window.fetch = original
      bindMutationReadiness(null)
      bindSessionDevice(null)
    }
  })
  const gated = [[], [], 'blocked', [], false]
  const blocked = [[true], [], 'blocked', ['refresh'], false]
  const changed = [[true], [], 'changed', ['refresh'], false]
  check('W18-756', result.queued, blocked)
  check('W18-757', result.disabled, gated)
  check('W18-758', result.full, gated)
  check('W18-759', result.expired, blocked)
  check('W18-760', result.version, changed)
  check('W18-761', result.options, blocked)
  check('W18-762', result.mixed, blocked)
  check('W18-763', result.extra, changed)
  const delivered = (version, value, status = 'confirmed', receipt = 'confirmed') => [
    [true],
    [[true, 'POST', true, { ...value, contextVersion: version.repeat(64), connectionEpoch: 'e1' }]],
    status,
    [receipt, 'refresh'],
    false,
  ]
  check('W18-764', result.choice, delivered('c', { choice: 'decline' }))
  check('W18-765', result.answer, delivered('a', { answers: { q: ['答复'] } }))
  check('W18-766', result.dismiss, delivered('b', { dismiss: true }))
  check('W18-768', result.conflict, delivered('a', { answers: { q: ['答复'] } }, 'changed', 'rejected'))
}
