import { computed, ref, watch, type Ref } from 'vue'
import { scopeKey, type SessionRef } from '../../domain/scope'
import type { PreferencePort } from '../../domain/preferences'
import type { useSessionDrafts } from './draftsStore'

type DraftReader = {
  selected: Ref<SessionRef | null>
  inputVerified: Readonly<Ref<boolean>>
  scopedRead<T>(scope: SessionRef, signal: AbortSignal, read: (signal: AbortSignal) => Promise<T>): Promise<T>
}

export function useDraftRecovery(
  drafts: ReturnType<typeof useSessionDrafts>,
  reader: DraftReader,
  port: Pick<PreferencePort, 'readPreferences'>,
  available: (scope: SessionRef) => boolean,
  current: (scope: SessionRef, signal: AbortSignal) => boolean,
  observe: (scope: SessionRef, account: string | null) => void,
) {
  const { selected, inputVerified } = reader
  const inputScope = computed(() => (inputVerified.value ? selected.value : null))
  const checkingDraft = ref(false)
  watch(selected, (scope) => (checkingDraft.value = !!drafts.draft(scope)), { flush: 'sync' })
  const images = computed(() => drafts.attachments(inputScope.value))
  const files = computed(() => drafts.fileAttachments(inputScope.value))

  // Publish a previous epoch's text only after the scoped reader and the
  // active editor both accept the same snapshot. This never replays attachments.
  const draft = computed({
    get: () => drafts.draft(checkingDraft.value ? inputScope.value : selected.value),
    set: (value: string) => {
      const row = selected.value
      if (row) drafts.updateDraft(row, value)
    },
  })
  const restoringDraft = ref(false)
  const canRestoreDraft = computed(
    () => !!selected.value && available(selected.value) && drafts.recoverable(selected.value),
  )
  const draftError = ref('')
  watch([selected, canRestoreDraft], () => (draftError.value = ''), { flush: 'sync' })
  async function restoreDraft() {
    const scope = selected.value
    if (!scope || !canRestoreDraft.value || restoringDraft.value) return
    const source = drafts.recoverySource(scope)
    const signal = AbortSignal.timeout(12000)
    draftError.value = ''
    restoringDraft.value = true
    try {
      const verified = await reader.scopedRead(scope, signal, (current) =>
        port.readPreferences(scope, current),
      )
      if (
        signal.aborted ||
        selected.value !== scope ||
        !current(scope, signal) ||
        !available(scope) ||
        drafts.recoverySource(scope) !== source ||
        scopeKey(verified) !== scopeKey(scope)
      )
        return
      // New input blocks recovery, but cannot mask a verified account change.
      observe(scope, verified.scope)
      drafts.recover(scope, verified.scope)
    } catch (error) {
      // scopedRead has already expired or revoked a denied selection.
      if (selected.value === scope && canRestoreDraft.value && drafts.recoverySource(scope) === source)
        draftError.value = error instanceof Error && error.message ? error.message : '未能复查草稿，请重试。'
    } finally {
      restoringDraft.value = false
    }
  }

  return {
    inputScope,
    checkingDraft,
    images,
    files,
    draft,
    draftError,
    restoringDraft,
    canRestoreDraft,
    restoreDraft,
  }
}
