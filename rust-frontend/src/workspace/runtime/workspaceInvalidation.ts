import { ref, type Ref } from 'vue'
import type { useEnvironmentRuntime } from '../../application/runtime/useEnvironmentRuntime'
import type { useWorkspaceRuntime } from '../../application/runtime/useWorkspaceRuntime'
import type { LifecycleAction } from '../../domain/lifecycle'
import { scopeKey, sessionRefKey, type EnvironmentRef, type SessionRef } from '../../domain/scope'
import type { useScopedPreferences, useSessionCatalog } from '../../features/catalog'
import type { useSessionDrafts } from '../../features/composer'
import type { PendingIndexSnapshot } from '../../ports/interactions'
import { clearReadingPositions } from '../../browserStorage'
import type { useTranscriptReader } from '../transcriptStore'

type Owners = {
  runtime: Pick<ReturnType<typeof useWorkspaceRuntime>, 'active' | 'stop' | 'cancel' | 'refresh' | 'schedule'>
  reader: Pick<
    ReturnType<typeof useTranscriptReader>,
    'selected' | 'forget' | 'revoke' | 'reset' | 'clearCache' | 'flushPosition' | 'cancelPosition'
  >
  environment: Pick<
    ReturnType<typeof useEnvironmentRuntime>,
    'clearAccounts' | 'forget' | 'manageableTargets'
  >
  projection: Pick<ReturnType<typeof useSessionCatalog>, 'forgetTargetState' | 'removeRow' | 'replaceCatalog'>
  prefs: Pick<ReturnType<typeof useScopedPreferences>, 'prune' | 'pull'>
  drafts: Pick<ReturnType<typeof useSessionDrafts>, 'prune' | 'forget' | 'forgetTarget' | 'clear'>
  retainOutgoing(keep?: (scope: SessionRef) => boolean): void
  pending: Ref<PendingIndexSnapshot[]>
  pendingSession(): EnvironmentRef | null
  dismissOpenSession(): void
  denyPendingTarget(target: string): void
  forgetListState(target: string): void
  revokePositions(scope: EnvironmentRef | SessionRef): void
  cancelDirectory(scope: SessionRef): void
  forgetTerminal(scope: SessionRef): void
  forgetTerminalTarget(target: string): void
  forgetUsage(target: string): void
  invalidateAttachmentReads(): void
  cancelProjectUpload(): void
  clearRetry(): void
  clearAppearance(): void
  clearInteractionPresentation(): void
  clearLocator(scope: SessionRef): void
  error: Ref<string>
  expired(): void
}

// An environment, reader or pending-index owner can discover a denial. Resolve
// their peers only when that event happens, after setup has bound all owners.
export function useWorkspaceInvalidation(resolve: () => Owners) {
  // A replacement account or configuration can keep the same row key.
  // Retire clipboard and input-history work with pending attachment reads.
  const editorGeneration = ref(0)
  function retireEditor(owners: Owners) {
    editorGeneration.value++
    owners.invalidateAttachmentReads()
  }
  function clearDeviceData() {
    const owners = resolve()
    owners.reader.flushPosition()
    owners.reader.clearCache()
    owners.environment.clearAccounts()
    clearReadingPositions()
    owners.dismissOpenSession()
    retireEditor(owners)
    owners.drafts.clear()
    owners.retainOutgoing()
    owners.clearAppearance()
    owners.prefs.prune([])
    void owners.runtime.refresh()
  }
  function expire() {
    const owners = resolve()
    if (!owners.runtime.active) return
    owners.runtime.stop()
    owners.reader.clearCache()
    owners.prefs.prune([])
    owners.drafts.clear()
    owners.retainOutgoing()
    owners.clearInteractionPresentation()
    owners.expired()
  }

  // A rejected preview may still own its original upload and resend command.
  // Retire the input together with the draft, never the operation journal.
  function discardInputs(target: string) {
    const owners = resolve()
    owners.revokePositions({ target })
    owners.forgetTerminalTarget(target)
    owners.forgetUsage(target)
    owners.projection.forgetTargetState(target)
    owners.forgetListState(target)
    owners.drafts.forgetTarget(target)
    owners.retainOutgoing((scope) => scope.target !== target)
    if (owners.reader.selected.value?.target === target) {
      owners.reader.cancelPosition()
      owners.reader.reset(true)
      retireEditor(owners)
      owners.cancelProjectUpload()
      owners.clearRetry()
    }
    // A new binding can reuse the epoch, thread and question keys. Require
    // a fresh full index before showing requests or accepting answers again.
    owners.denyPendingTarget(target)
  }
  function clearDeniedTarget(target: string, manageable: Set<string>) {
    const owners = resolve()
    manageable.delete(target)
    owners.environment.forget(target)
    owners.drafts.prune({}, manageable)
    owners.projection.replaceCatalog(target, { kind: 'unavailable', target })
    const selected = owners.reader.selected.value
    if (selected?.target === target) owners.reader.revoke(selected)
    if (owners.pendingSession()?.target === target) owners.dismissOpenSession()
  }
  function denyLiveTarget(target: string) {
    const { runtime, environment } = resolve()
    // A refresh started before the denial may still hold an authorized projection.
    runtime.cancel()
    clearDeniedTarget(target, environment.manageableTargets())
    runtime.schedule()
  }
  function forgetPreview(owners: Owners, scope: SessionRef) {
    const key = sessionRefKey(scope)
    owners.retainOutgoing((other) => sessionRefKey(other) !== key)
  }
  function forgetForbidden(scope: SessionRef) {
    const owners = resolve()
    // A directory response started before this denial is not evidence of
    // restored access, even when the target still has the same epoch.
    owners.cancelDirectory(scope)
    owners.revokePositions(scope)
    owners.clearLocator(scope)
    owners.reader.revoke(scope)
    owners.forgetTerminal(scope)
    owners.projection.removeRow(scope, true)
    const { pending } = owners
    const key = scopeKey(scope)
    pending.value = pending.value.map((index) =>
      scopeKey(index) === key
        ? { ...index, items: index.items.filter((item) => item.threadId !== scope.threadId) }
        : index,
    )
    forgetPreview(owners, scope)
    owners.drafts.forget(scope)
    owners.error.value = '会话授权已变化，正在重新核对目录。'
    owners.runtime.schedule()
  }
  function applyLifecycleResult(scope: SessionRef, action: LifecycleAction) {
    if (action === 'rename') return
    const owners = resolve()
    owners.reader.forget(scope)
    const selected = owners.reader.selected.value
    if (selected && sessionRefKey(selected) === sessionRefKey(scope)) owners.reader.reset()
    owners.projection.removeRow(scope, action === 'delete')
    if (action === 'delete') {
      owners.drafts.forget(scope)
      forgetPreview(owners, scope)
      // Persisted preferences are pruned by the service after confirmed deletion.
      void owners.prefs.pull(scope, 0, true)
    }
  }
  return {
    editorGeneration,
    clearDeviceData,
    expire,
    discardInputs,
    clearDeniedTarget,
    denyLiveTarget,
    forgetForbidden,
    applyLifecycleResult,
  }
}
