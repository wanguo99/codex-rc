import assert from 'node:assert/strict'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import vue from '@vitejs/plugin-vue'
import { createServer } from 'vite'
import { effectScope, nextTick, ref, shallowRef } from 'vue'

const vite = await createServer({
  root: fileURLToPath(new URL('../../', import.meta.url)),
  configFile: false,
  plugins: [vue()],
  appType: 'custom',
  server: { middlewareMode: true, watch: null, ws: false },
  logLevel: 'silent',
})
test.after(() => vite.close())
const { useWorkspacePanels } = await vite.ssrLoadModule('/src/workspace/workspacePanels.ts')
const { useSessionDialogs } = await vite.ssrLoadModule('/src/workspace/sessionDialogs.ts')
const tick = async () => {
  await nextTick()
  await new Promise((resolve) => setImmediate(resolve))
}

const views = {
  settings: 'SettingsDialog',
  records: 'OperationHistoryPanel',
  batch: 'SessionBatchPanel',
  create: 'WorkspaceDialog',
  lifecycle: 'LifecycleDialog',
  menu: 'SessionManagement',
  tasks: 'taskView',
}
const row = { target: 'a', epoch: '1', threadId: 'one' }
function setup(t) {
  const scope = effectScope()
  t.after(() => scope.stop())
  const actions = [],
    toast = []
  const calls = Object.fromEntries(Object.keys(views).map((k) => [k, []]))
  const loaders = Object.fromEntries(
    Object.keys(calls).map((k) => [
      k,
      () => {
        const req = Promise.withResolvers()
        calls[k].push(req)
        return req.promise
      },
    ]),
  )
  const p = {
    settingsPanel: ref(),
    recordContext: shallowRef(null),
    batchMode: ref(false),
    creationOpen: ref(false),
    managementAction: ref(null),
    menuSection: ref(),
    managedRow: shallowRef(),
    menuRow: shallowRef(),
    managementAnchor: shallowRef(null),
    closeSettings() {
      p.settingsPanel.value = undefined
      actions.push('settings')
    },
    closeRecords() {
      p.recordContext.value = null
      actions.push('records')
    },
    closeCreate() {
      p.creationOpen.value = false
      actions.push('create')
    },
    closeManagementAction() {
      p.managementAction.value = null
      actions.push('lifecycle')
    },
    closeManagement(restore = true) {
      p.menuRow.value = undefined
      p.managedRow.value = undefined
      p.menuSection.value = undefined
      actions.push(restore ? 'close' : 'menu')
    },
    previewForward(value) {
      actions.push(value)
    },
    showToast(value) {
      toast.push(value)
    },
  }
  function open(name, selection = row) {
    if (name === 'settings') p.settingsPanel.value = 'personal'
    else if (name === 'records') p.recordContext.value = { selection }
    else if (name === 'batch') p.batchMode.value = true
    else if (name === 'create') p.creationOpen.value = true
    else {
      p.managedRow.value = p.menuRow.value = selection
      if (name === 'lifecycle') p.managementAction.value = 'rename'
      if (name === 'tasks') p.menuSection.value = 'children'
    }
  }
  const panels = scope.run(() => useWorkspacePanels(p, loaders))
  return { scope, p, panels, calls, open, actions, toast }
}
const result = (name) => ({
  default: { name },
  MessageSearchPanel: { name: name + '-search' },
  SessionDetailsDialog: { name: name + '-details' },
})
for (const [name, view] of Object.entries(views)) {
  test('panels: ' + name + ' rejects only its current request and can be opened again', async (t) => {
    const { p, panels, open, calls, actions, toast } = setup(t)
    open(name)
    await tick()
    assert.equal(
      panels.pendingLabel.value,
      name === 'settings' ? '正在打开面板' : name === 'batch' ? undefined : '正在加载会话操作',
    )
    assert.equal(calls[name].length, 1)
    calls[name][0].reject(new Error('failed'))
    await tick()
    assert.equal(panels[view].value, undefined)
    assert.equal(toast.length, 1)
    assert.match(toast[0], /加载失败/)
    if (name === 'batch') assert.equal(p.batchMode.value, false)
    else assert.deepEqual(actions, ['tasks', 'menu'].includes(name) ? [false, 'menu'] : [name])
    if (name === 'tasks') calls.menu[0].reject(new Error('cancelled sibling'))
    open(name)
    await tick()
    assert.equal(calls[name].length, 2)
    if (name === 'tasks') calls.menu[1].resolve(result('menu'))
    const latest = result(name)
    calls[name][1].resolve(latest)
    await tick()
    assert.equal(panels[view].value, latest.default)
    assert.equal(panels.pendingLabel.value, undefined)
    assert.equal(toast.length, 1)
  })
  test('panels: ' + name + ' ignores close/reopen and scope disposal races', async (t) => {
    const { scope, p, panels, open, calls, actions, toast } = setup(t)
    open(name)
    await tick()
    if (name === 'batch') p.batchMode.value = false
    else panels.cancelDialogLoad()
    open(name)
    await tick()
    const initial = actions.slice()
    assert.equal(calls[name].length, 2)
    calls[name][0].reject(new Error('superseded'))
    await tick()
    assert.deepEqual(actions, initial)
    scope.stop()
    calls[name][1].resolve(result('obsolete'))
    await tick()
    assert.deepEqual(toast, [])
    assert.equal(panels[view].value, undefined)
    assert.equal(panels.SessionDetailsDialog.value, undefined)
    assert.equal(panels.MessageSearchPanel.value, undefined)
  })
}
test('panels: a new generation replaces a pending menu and all its named views', async (t) => {
  const { panels, calls, open } = setup(t)
  open('menu')
  await tick()
  open('menu', { ...row })
  await tick()
  assert.equal(calls.menu.length, 1)
  open('menu', { ...row, epoch: '2' })
  await tick()
  assert.equal(calls.menu.length, 2)
  calls.menu[0].resolve(result('old'))
  await tick()
  assert.equal(panels.MessageSearchPanel.value, undefined)
  assert.equal(panels.SessionDetailsDialog.value, undefined)
  const next = result('new')
  calls.menu[1].resolve(next)
  await tick()
  assert.equal(panels.SessionManagement.value, next.default)
  assert.equal(panels.MessageSearchPanel.value, next.MessageSearchPanel)
  assert.equal(panels.SessionDetailsDialog.value, next.SessionDetailsDialog)
})
test('panels: a loaded parent cannot consume the pending records cancel', async (t) => {
  const { panels, p, calls, open, actions, toast } = setup(t)
  open('settings')
  await tick()
  calls.settings[0].resolve(result('settings'))
  await tick()
  open('records')
  await tick()
  assert.equal(panels.pendingLabel.value, '正在加载会话操作')
  panels.cancelDialogLoad()
  calls.records[0].reject(new Error('dismissed'))
  await tick()
  assert.deepEqual(actions, ['records'])
  assert.equal(p.settingsPanel.value, 'personal')
  assert.deepEqual(toast, [])
})
test('panels: floating plan leaves the workspace accessible, one simultaneous failure owns cleanup', async (t) => {
  const { panels, p, calls, open, actions, toast } = setup(t)
  open('menu')
  p.menuSection.value = 'plan'
  await tick()
  assert.equal(panels.pendingLabel.value, undefined)
  calls.menu[0].reject(new Error('menu'))
  calls.tasks[0].reject(new Error('task'))
  await tick()
  assert.deepEqual(actions, [false, 'menu'])
  assert.equal(toast.length, 1)
})

function sessionDialogs(t) {
  const scope = effectScope()
  const selected = shallowRef(row),
    archived = ref(false),
    toast = []
  class Anchor {
    isConnected = true
    closest() {
      return null
    }
  }
  const anchor = new Anchor()
  globalThis.HTMLElement = Anchor
  globalThis.document = { activeElement: anchor }
  t.after(() => {
    scope.stop()
    delete globalThis.document
    delete globalThis.HTMLElement
  })
  const dialog = scope.run(() => useSessionDialogs(selected, archived, (text) => toast.push(text)))
  return { scope, selected, archived, toast, anchor, dialog }
}
for (const [kind, view, active] of [
  ['settings', 'ModelPermissionsDialog', 'settingsRef'],
  ['history', 'HistorySearchPanel', 'historySearchRef'],
  ['quota', 'QuotaDetailsDialog', 'quotaRef'],
]) {
  test('session dialogs: ' + kind + ' ignores a resolved import after unmount', async (t) => {
    const { dialog, anchor, scope, toast } = sessionDialogs(t)
    const pending = dialog.openSessionDialog(kind, anchor)
    scope.stop()
    await pending
    assert.equal(dialog[active].value, null)
    assert.equal(dialog[view].value, undefined)
    assert.deepEqual(toast, [])
  })
  test(
    'session dialogs: ' + kind + ' observes transient archive changes, replacement and focus transfer',
    async (t) => {
      const { dialog, anchor, archived, selected, toast } = sessionDialogs(t)
      const open = () => dialog.openSessionDialog(kind, anchor)
      for (const invalidate of [
        () => {
          archived.value = true
          archived.value = false
        },
        () => {
          selected.value = { ...row, epoch: '2' }
          selected.value = row
        },
        () => {
          document.activeElement = {}
        },
        () => {
          dialog.openSessionDialog('details', anchor)
        },
      ]) {
        const stale = open()
        invalidate()
        await stale
        assert.equal(dialog[active].value, null)
        assert.equal(dialog[view].value, undefined)
        document.activeElement = anchor
      }
      assert.equal(dialog.detailRef.value, row)
      dialog.closeSessionDialog()
      await open()
      assert.equal(dialog[active].value, row)
      assert.equal(dialog.inspectionOrigin.value, anchor)
      assert.ok(dialog[view].value)
      assert.deepEqual(toast, [])
      archived.value = true
      await tick()
      assert.equal(dialog[active].value, null)
    },
  )
}
test('session dialogs: immediate details are cleared when the workspace is disposed', async (t) => {
  const { scope, dialog, anchor } = sessionDialogs(t)
  await dialog.openSessionDialog('details', anchor)
  assert.equal(dialog.detailRef.value, row)
  scope.stop()
  assert.equal(dialog.detailRef.value, null)
  assert.equal(dialog.inspectionOrigin.value, undefined)
})
