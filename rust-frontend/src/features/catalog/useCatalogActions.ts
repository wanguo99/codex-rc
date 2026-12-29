import { ref } from 'vue'
import type { Organization } from '../../domain/preferences'
import type { SessionRef } from '../../domain/scope'
import type { SessionRowRef as Row } from './sessionCatalogStore'
import type { useScopedPreferences } from './preferencesStore'

// Only the latest visible reply can be marked read. Pending approvals have an
// independent lifecycle and are never acknowledged by a preference edit.
export function useCatalogActions(
  prefs: ReturnType<typeof useScopedPreferences>,
  currentRow: (ref: SessionRef) => Row | undefined,
  active: () => boolean,
) {
  const preferenceError = ref('')
  async function changePreference(row: SessionRef, apply: (data: Organization) => void) {
    preferenceError.value = ''
    if (!currentRow(row) || !prefs.editable(row) || !active()) return false
    try {
      return await prefs.change(row, apply)
    } catch (e) {
      preferenceError.value = (e as Error).message
      return false
    }
  }
  function togglePin(row: Row) {
    void changePreference(row, (data) => {
      data.pins = data.pins.includes(row.threadId)
        ? data.pins.filter((id) => id !== row.threadId)
        : [...data.pins, row.threadId]
    })
  }
  function markSeen(ref: SessionRef) {
    const row = currentRow(ref)
    if (
      active() &&
      row &&
      document.visibilityState === 'visible' &&
      prefs.loaded(row) &&
      row.thread.lastAgentVersion &&
      prefs.data(row).seen[row.threadId] !== row.thread.lastAgentVersion
    ) {
      void prefs.markSeen(ref, row.thread.lastAgentVersion, () => currentRow(ref)?.thread.lastAgentVersion)
    }
  }

  return { preferenceError, changePreference, togglePin, markSeen }
}
