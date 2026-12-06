import { computed, shallowRef } from 'vue'

export type SessionFilterKind = 'device' | 'status' | 'directory' | 'tag'
export type SessionFilterSelection = { kind: SessionFilterKind; value: string }
export type SessionFilterOption = { value: string; label: string; title?: string; action?: boolean }
export type SessionFilterGroup = {
  kind: SessionFilterKind
  label: string
  options: readonly SessionFilterOption[]
}

// A single discriminated selection is the source of truth. Adapt the existing
// status/device/directory/tag consumers without leaving hidden active filters.
export function useSessionFilters<S extends string>(initialStatus: S, allStatus: S) {
  const selection = shallowRef<SessionFilterSelection>({ kind: 'status', value: initialStatus })
  function select(kind: SessionFilterKind, value: string) {
    if (selection.value.kind !== kind || selection.value.value !== value) selection.value = { kind, value }
  }
  function chooseKind(kind: SessionFilterKind) {
    if (selection.value.kind !== kind) select(kind, kind === 'status' ? allStatus : '')
  }
  function dimension(kind: Exclude<SessionFilterKind, 'status'>) {
    return computed({
      get: () => (selection.value.kind === kind ? selection.value.value : ''),
      set: (value: string) => {
        // Clearing an inactive dimension during catalog reconciliation must
        // not overwrite the current visible selection.
        if (value || selection.value.kind === kind) select(kind, value)
      },
    })
  }
  return {
    selection,
    chooseKind,
    chooseValue: (value: string) => select(selection.value.kind, value),
    status: computed<S>({
      get: () => (selection.value.kind === 'status' ? (selection.value.value as S) : allStatus),
      set: (value) => select('status', value),
    }),
    device: dimension('device'),
    directory: dimension('directory'),
    tag: dimension('tag'),
  }
}
