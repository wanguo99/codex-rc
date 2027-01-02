import { check } from './check.mjs'

export async function entry(page) {
  const observations = await page.evaluate(async () => {
    const { useTerminalWorkspace } = await import('/src/features/terminal/index.ts')
    const { createApp, ref, h } = window.Vue
    function probe(enabled) {
      const row = { target: 'east', epoch: 'current', threadId: 'one', thread: {} }
      const current = ref(row),
        archived = ref(false),
        modal = ref(false)
      let valid = true,
        prepared = 0,
        inspected = 0,
        cancelled = 0,
        host
      const app = createApp({
        setup() {
          host = useTerminalWorkspace({
            sshTerminalEnabled: enabled,
            current,
            inspection: current,
            archived,
            workspaceModalOpen: modal,
            versions: ref({ east: { epoch: 'current' } }),
            environments: ref([{ target: row.target, connection: 'online', manageable: true }]),
            valid: () => valid,
            device: () => 'sample',
            showToast: () => {
              throw Error('Unexpected terminal prompt')
            },
            transport: {
              inspect: () => {
                inspected++
              },
              prepare: () => {
                prepared++
                return {
                  cancel: () => {
                    cancelled++
                  },
                }
              },
            },
          })
          return () => h('div')
        },
      })
      app.mount(document.createElement('div'))
      const sample = () => {
        host.openTerminal()
        return [!!host.terminalEntry.value, !!host.terminal.value, prepared, inspected]
      }
      const out = {}
      try {
        host.reportTerminal(row, '已连接')
        modal.value = true
        out.gate = [!!host.terminalLabel(row), ...sample()]
        modal.value = false
        current.value = undefined
        out.empty = sample()
        current.value = { ...row, loaded: false }
        out.history = sample()
        current.value = { ...row, loaded: true }
        archived.value = true
        out.archived = [!!host.terminalLabel(row), ...sample()]
        archived.value = false
        valid = false
        out.stale = sample()
        valid = true
        out.open = sample()
        out.repeat = sample()
      } finally {
        app.unmount()
      }
      out.cancelled = cancelled
      return out
    }
    return [probe(false), probe(true)]
  })
  const [off, on] = observations
  const hidden = [false, false, 0, 0]
  const blocked = [true, false, 0, 0]
  const opened = [true, true, 1, 0]
  check(
    'W23-001',
    [off.gate, off.open, off.cancelled, on.gate, on.archived],
    [[false, ...hidden], hidden, 0, [true, ...blocked], [false, ...hidden]],
  )
  check(
    'W23-002',
    [
      on.empty,
      on.history,
      on.archived.slice(1),
      on.gate.slice(1),
      on.stale,
      on.open,
      on.repeat,
      on.cancelled,
    ],
    [hidden, hidden, hidden, blocked, blocked, opened, opened, 1],
  )
}
