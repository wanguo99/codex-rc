import { computed, shallowRef } from 'vue'

export type SessionFilterKind = 'device' | 'status'
export type SessionFilterSelection = { kind: SessionFilterKind; value: string }
export type SessionFilterOption = { value: string; label: string; title?: string; action?: boolean }
export type SessionFilterGroup = {
  kind: SessionFilterKind
  label: string
  options: readonly SessionFilterOption[]
}

// Device and status are mutually exclusive. An archived link opens the status filter.
export function useSessionFilters<S extends string>(initialStatus: S, allStatus: S) {
  const selection = shallowRef<SessionFilterSelection>(
    initialStatus === allStatus ? { kind: 'device', value: '' } : { kind: 'status', value: initialStatus },
  )
  function select(kind: SessionFilterKind, value: string) {
    if (selection.value.kind !== kind || selection.value.value !== value) selection.value = { kind, value }
  }
  function chooseKind(kind: SessionFilterKind) {
    if (selection.value.kind !== kind) select(kind, kind === 'status' ? allStatus : '')
  }
  return {
    selection,
    showDevices: (target = '') => select('device', target),
    chooseKind,
    chooseValue: (value: string) => select(selection.value.kind, value),
    status: computed<S>({
      get: () => (selection.value.kind === 'status' ? (selection.value.value as S) : allStatus),
      set: (value) => select('status', value),
    }),
    device: computed({
      get: () => (selection.value.kind === 'device' ? selection.value.value : ''),
      set: (value: string) => {
        // Removing a stale device must not clear an active status filter.
        if (value || selection.value.kind === 'device') select('device', value)
      },
    }),
  }
}
