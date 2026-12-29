import { computed, nextTick, ref, shallowRef, watch, type Ref } from 'vue'
import { interactionKey } from '../../domain/scope'
import type InteractionPanel from './InteractionPanel.vue'
import { keyOf, type Entry } from './dock'
import { restoreControl } from './interactionFocus'

export function useDockFocus(windows: Readonly<Ref<Entry[]>>, stack: Ref<HTMLElement | null>) {
  const frontKey = ref('')
  const front = computed(
    () => windows.value.find((entry) => entry.key === frontKey.value) ?? windows.value[0],
  )
  const panels = new Map<string, InstanceType<typeof InteractionPanel>>()
  const origins = new Map<string, HTMLElement>()
  let manualFocus: { scope: string; origin: HTMLElement | null; key?: string } | null = null
  watch(front, (entry) => {
    frontKey.value = entry?.key ?? ''
  })
  function panelRef(key: string, value: unknown) {
    if (value) panels.set(key, value as InstanceType<typeof InteractionPanel>)
    else panels.delete(key)
  }
  function rememberFocus(key: string, event: FocusEvent) {
    const previous = event.relatedTarget
    if (previous instanceof HTMLElement && previous !== document.body && !stack.value?.contains(previous)) {
      origins.set(key, previous)
    }
  }
  function restoreFocus(key: string) {
    const active = front.value
    if (active?.batch && interactionKey(active.group.source.scope, active.request.key) === key)
      key = active.key
    const origin = origins.get(key)
    origins.delete(key)
    if (!panels.get(key)?.element?.contains(document.activeElement)) return
    restore.value = { key, origin }
  }
  // Closing a card mutates the visible stack *after* capturing focus. A plain
  // nextTick here can run before Vue schedules that render. Restore only after
  // the replacement panel is mounted and only if focus was actually lost.
  const restore = shallowRef<{ key: string; origin?: HTMLElement }>()
  watch(
    restore,
    (intent) => {
      if (!intent) return
      restore.value = undefined
      const { key, origin } = intent
      const entry = front.value
      const next = entry && entry.key !== key ? panels.get(entry.key) : null
      // An enabled approval can have taken focus during the same render.
      if (origin && next && entry) origins.set(entry.key, origin)
      if (document.activeElement !== document.body || stack.value?.closest('[inert]')) return
      if (next?.element) next.focusPreview(true)
      else restoreControl(origin)
    },
    { flush: 'post' },
  )
  function bringForward(entry: Entry) {
    if (entry.key === front.value?.key) return
    manualFocus = null
    const origin = front.value && origins.get(front.value.key)
    if (origin) origins.set(entry.key, origin)
    frontKey.value = entry.key
    void nextTick(() => {
      if (front.value?.key === entry.key && !stack.value?.closest('[inert]'))
        panels.get(entry.key)?.focusPreview(true)
    })
  }
  function ownsManualFocus(entry: Entry) {
    return manualFocus?.scope === keyOf(entry.group.source.scope)
  }
  function focusManual() {
    const intent = manualFocus
    if (!intent) return
    void nextTick(async () => {
      if (manualFocus !== intent) return
      const entry = windows.value.find((entry) => keyOf(entry.group.source.scope) === intent.scope)
      const active = document.activeElement
      const former = intent.key ? panels.get(intent.key)?.element : null
      if (
        active &&
        active !== document.body &&
        active !== intent.origin &&
        !former?.contains(active) &&
        !(entry && panels.get(entry.key)?.element?.contains(active))
      ) {
        manualFocus = null
        return
      }
      if (!entry) return
      intent.key = entry.key
      frontKey.value = entry.key
      await nextTick()
      const panel = panels.get(entry.key)
      if (manualFocus !== intent || !panel) return
      if (intent.origin) origins.set(entry.key, intent.origin)
      panel.focusPreview()
      if (entry.request || !entry.group.loading) manualFocus = null
    })
  }

  function cancelManual(scope: string) {
    if (manualFocus?.scope === scope) manualFocus = null
  }
  function beginManual(scope: string, trigger?: HTMLElement | null) {
    const previous = document.activeElement
    manualFocus = { scope, origin: trigger ?? (previous instanceof HTMLElement ? previous : null) }
  }
  function clearFocus() {
    manualFocus = null
    restore.value = undefined
    origins.clear()
    frontKey.value = ''
  }
  return {
    front,
    panelRef,
    rememberFocus,
    restoreFocus,
    bringForward,
    beginManual,
    ownsManualFocus,
    cancelManual,
    focusManual,
    clearFocus,
  }
}
