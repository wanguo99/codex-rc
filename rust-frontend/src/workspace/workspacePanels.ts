import { computed, nextTick, onScopeDispose, shallowRef, type Ref } from 'vue'
import { sessionRefKey, type SessionRef } from '../domain/scope'
import type { TaskSection } from '../domain/session'
import { loadBatchPanel, loadWorkspaceDialog, loadLifecycleDialog } from '../features/lifecycle'
import { loadOperationHistoryPanel } from '../features/operations'
import { loadSettingsDialog } from '../features/settings'
import { loadTaskProgress } from '../features/tasks'
import { useDialogLoader } from '../shared/ui/dialogLoader'
import { restoreLostFocus } from '../shared/accessibility/dialogFocus'

type Source<T> = Readonly<Ref<T>>
type Panels = {
  settingsPanel: Source<string | undefined>
  closeSettings: () => void
  recordContext: Source<object | null>
  closeRecords: () => void
  batchMode: Ref<boolean>
  creationOpen: Source<boolean>
  closeCreate: () => void
  managedRow: Source<SessionRef | undefined>
  managementAction: Source<string | null>
  closeManagementAction: () => void
  menuRow: Source<SessionRef | undefined>
  menuSection: Source<TaskSection | undefined>
  managementAnchor: Source<HTMLElement | null>
  closeManagement: (restoreFocus?: boolean) => void
  previewForward: (open: boolean) => void
  showToast: (message: string) => void
}

const panelModules = {
  settings: loadSettingsDialog,
  records: loadOperationHistoryPanel,
  batch: loadBatchPanel,
  create: loadWorkspaceDialog,
  lifecycle: loadLifecycleDialog,
  menu: () => import('./SessionManagement.vue'),
  tasks: loadTaskProgress,
}

// The business features own intent and permissions. This scope only loads
// views, selects the pending modal and restores focus on a failed menu load.
export function useWorkspacePanels(panels: Panels, modules = panelModules) {
  const { showToast } = panels
  const SettingsDialog = useDialogLoader(
    () => panels.settingsPanel.value,
    modules.settings,
    panels.closeSettings,
    () => showToast('设置面板加载失败，请刷新页面后重试。'),
  )
  const OperationHistoryPanel = useDialogLoader(
    () => panels.recordContext.value,
    modules.records,
    panels.closeRecords,
    showToast,
  )
  const SessionBatchPanel = useDialogLoader(
    () => panels.batchMode.value,
    modules.batch,
    () => {
      panels.batchMode.value = false
    },
    showToast,
  )
  const WorkspaceDialog = useDialogLoader(
    () => panels.creationOpen.value,
    modules.create,
    panels.closeCreate,
    showToast,
  )
  const lifecycle = computed(() => {
    const row = panels.managedRow.value
    const action = panels.managementAction.value
    return row && action && sessionRefKey(row) + action
  })
  const LifecycleDialog = useDialogLoader(
    () => lifecycle.value,
    modules.lifecycle,
    panels.closeManagementAction,
    showToast,
  )

  let mounted = true
  onScopeDispose(() => {
    mounted = false
  })
  function cancelMenuLoad() {
    const anchor = panels.managementAnchor.value
    panels.previewForward(false)
    panels.closeManagement(false)
    void nextTick(() => {
      if (mounted && !panels.menuRow.value) restoreLostFocus(anchor)
    })
  }

  // Re-evaluating a catalog row does not create another intent. A different
  // target, epoch, thread, or task does. Both imports may proceed in parallel.
  const menu = computed(() => {
    const row = panels.menuRow.value
    if (!row || panels.managementAction.value) return
    return sessionRefKey(row) + (panels.menuSection.value ?? '')
  })
  const MessageSearchPanel = shallowRef<typeof import('../MessageSearchPanel.vue').default>()
  const SessionDetailsDialog = shallowRef<typeof import('./SessionDetailsDialog.vue').default>()
  const SessionManagement = useDialogLoader(
    () => menu.value,
    modules.menu,
    cancelMenuLoad,
    showToast,
    (module) => {
      MessageSearchPanel.value = module.MessageSearchPanel
      SessionDetailsDialog.value = module.SessionDetailsDialog
    },
  )
  const taskView = useDialogLoader(
    () => panels.menuSection.value && menu.value,
    modules.tasks,
    cancelMenuLoad,
    showToast,
  )

  // The same state that displays the loading shell chooses its cancel action.
  // A loaded sibling must not consume another panel's close or Escape.
  const sessionPanel = (cancel: () => void) => ({ label: '正在加载会话操作', cancel })
  const pending = computed(() => {
    if (panels.settingsPanel.value && !SettingsDialog.value)
      return { label: '正在打开面板', cancel: panels.closeSettings }
    if (panels.recordContext.value && !OperationHistoryPanel.value) return sessionPanel(panels.closeRecords)
    if (panels.creationOpen.value && !WorkspaceDialog.value) return sessionPanel(panels.closeCreate)
    if (!panels.managedRow.value || panels.menuSection.value === 'plan') return
    if (lifecycle.value) return LifecycleDialog.value ? undefined : sessionPanel(panels.closeManagementAction)
    if (!SessionManagement.value || (panels.menuSection.value && !taskView.value))
      return sessionPanel(panels.closeManagement)
  })
  function cancelDialogLoad() {
    pending.value?.cancel()
  }

  return {
    SettingsDialog,
    OperationHistoryPanel,
    SessionBatchPanel,
    WorkspaceDialog,
    LifecycleDialog,
    SessionManagement,
    MessageSearchPanel,
    SessionDetailsDialog,
    taskView,
    pendingLabel: computed(() => pending.value?.label),
    cancelDialogLoad,
  }
}
