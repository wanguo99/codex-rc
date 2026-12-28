import { useTemplateRef, computed, ref, shallowRef, nextTick, useId, type Ref } from 'vue'
import { restoreLostFocus } from '../../shared/accessibility/dialogFocus'
import type ToolRail from './ToolRail.vue'
import type { RailAction } from './ToolRail.vue'
import type WorkspaceChatHeader from './WorkspaceChatHeader.vue'
import type WorkspaceListHeader from './WorkspaceListHeader.vue'
import { useDesktopRail } from './desktopRail'

interface Panels {
  canManageUsers?: boolean
  tutorialOpen?: boolean
  usersOpen?: boolean
  connectionsOpen?: boolean
  connectionsLocked?: boolean
}
interface Navigation {
  settingsPanel: Ref<'settings' | 'version' | undefined>
  mobile: Ref<boolean>
  mobileChat: Ref<boolean>
  drawerOpen: Ref<boolean>
  pinned: Ref<boolean>
  closeDrawer: (restoreFocus?: boolean) => void
  preparePanel: () => Promise<void>
  open: Record<'connections' | 'users' | 'tutorial', () => void>
  closeManagement: () => void
  sessions: () => void
}
export function usePanelNavigation(props: Panels, options: Navigation) {
  const {
    mobile,
    mobileChat,
    drawerOpen,
    pinned,
    settingsPanel,
    closeDrawer,
    preparePanel,
    open,
    closeManagement,
    sessions,
  } = options
  const connectionEntry = shallowRef<HTMLButtonElement | null>(null)
  const loadingSettings = ref(false)
  let preparation = 0
  const activePanel = computed(
    () =>
      settingsPanel.value ??
      (props.usersOpen
        ? 'users'
        : props.tutorialOpen
          ? 'tutorial'
          : props.connectionsOpen
            ? 'connections'
            : undefined),
  )
  function focusMobile() {
    if (mobileChat.value) chatHeader.value?.focusBack()
    else listHeader.value?.focusRail()
  }
  function restoreDesktop(trigger?: HTMLButtonElement | null) {
    restoreLostFocus(trigger)
    // A short desktop rail can hide its footer below the fold.
    if (trigger?.matches(':focus')) trigger.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }
  function restoreRailFocus() {
    // A breakpoint change replaces the opener. Capture the current launcher before aria-expanded resets.
    const launcher = toolRail.value?.trigger('panel')
    const trigger = connectionEntry.value
    connectionEntry.value = null
    void nextTick(() => {
      if (activePanel.value) return
      restoreLostFocus(trigger)
      restoreDesktop(launcher)
      if (mobile.value && document.activeElement === document.body) focusMobile()
    })
  }
  function restoreAccountFocus() {
    void nextTick(() => {
      if (mobile.value) focusMobile()
      else restoreDesktop(toolRail.value?.trigger('account'))
    })
  }
  function closeSettings(restoreFocus = true) {
    preparation++
    loadingSettings.value = false
    settingsPanel.value = undefined
    if (restoreFocus) restoreRailFocus()
    return true
  }
  const desktopRail = useDesktopRail(pinned, mobile)
  const railOpen = computed(() => (mobile.value ? drawerOpen.value : desktopRail.expanded.value))
  const railId = useId()
  const railNavigation = computed(() => ({ id: railId, expanded: drawerOpen.value, drawer: true }))
  const toolRail = useTemplateRef<InstanceType<typeof ToolRail>>('toolRail')
  const chatHeader = ref<InstanceType<typeof WorkspaceChatHeader> | null>(null)
  const listHeader = useTemplateRef<InstanceType<typeof WorkspaceListHeader>>('listHeader')
  function dismissRail() {
    if (mobile.value) closeDrawer()
    else desktopRail.dismissPreview()
  }
  function navigate(action: RailAction) {
    if (props.connectionsLocked) return
    if (action === settingsPanel.value) {
      closeSettings()
      return
    }
    if (settingsPanel.value) closeSettings(false)
    const opensManagement = action === 'connections' || action === 'users' || action === 'tutorial'
    if (props.connectionsOpen && !opensManagement) closeManagement()
    closeDrawer(action === 'sessions')
    // Panels are centered beside the rail. A delayed hover collapse must not
    // move a control between pointerdown and pointerup. A pinned rail stays open.
    if (!mobile.value && action !== 'sessions') desktopRail.dismissPreview()
    switch (action) {
      case 'sessions':
        sessions()
        break
      case 'connections':
      case 'users':
      case 'tutorial':
        if (action !== 'users' || props.canManageUsers) open[action]()
        break
      case 'settings':
      case 'version':
        settingsPanel.value = action
        if (action === 'settings') {
          const ticket = ++preparation
          loadingSettings.value = true
          void preparePanel().finally(() => {
            if (ticket === preparation) loadingSettings.value = false
          })
        }
        break
    }
  }
  function configureConnections(event: MouseEvent) {
    if (props.connectionsOpen || props.connectionsLocked) return
    connectionEntry.value = event.currentTarget instanceof HTMLButtonElement ? event.currentTarget : null
    navigate('connections')
  }

  return {
    connectionEntry,
    loadingSettings,
    activePanel,
    restoreRailFocus,
    restoreAccountFocus,
    closeSettings,
    desktopRail,
    railOpen,
    railId,
    railNavigation,
    chatHeader,
    dismissRail,
    navigate,
    configureConnections,
  }
}
