import type { Ref } from 'vue'
import { sessionChanged, sessionRefKey, type SessionRef, type EnvironmentScope } from '../../domain/scope'
import { extendInputs } from '../../features/composer'
import type { LifecyclePort } from '../../ports/lifecycle'
import type { ModelCatalogPort } from '../../ports/models'
import type { TranscriptPort } from '../../ports/transcript'
import type { useTranscriptReader } from '../transcriptStore'

type Source = ModelCatalogPort &
  Pick<LifecyclePort, 'readDeleteDiagnostics' | 'readResumeEndpoint'> &
  Pick<TranscriptPort, 'readTranscript'>

type SessionQueries = {
  reader: Pick<ReturnType<typeof useTranscriptReader>, 'selected' | 'scopedRead' | 'transcript'>
  settingsRef: Readonly<Ref<SessionRef | null | undefined>>
  terminal: Readonly<Ref<EnvironmentScope | null>>
  managedRow: Readonly<Ref<SessionRef | null | undefined>>
  archived: Readonly<Ref<boolean>>
  sameSelection(scope: SessionRef): boolean
  identityCurrent(signal: AbortSignal): boolean
  lifecycleScopeAvailable(scope: SessionRef): boolean
  canDelete(): boolean
}

// Dialog reads are tied to their own selection. The editor borrows the
// reader's cancellation scope but never moves its transcript cursor.
export function sessionQueries(source: Source, options: SessionQueries) {
  const { reader, managedRow, archived } = options
  function settings<T>(read: (scope: SessionRef, signal: AbortSignal) => Promise<T>) {
    return (signal: AbortSignal) => {
      const scope = options.settingsRef.value
      if (!scope || !options.sameSelection(scope)) throw sessionChanged()
      return reader.scopedRead(scope, signal, (scoped) => read(scope, scoped))
    }
  }
  function loadInputHistory(initial: readonly string[], signal: AbortSignal) {
    const row = reader.selected.value
    if (!row) return Promise.resolve([...initial])
    const archivedView = archived.value
    return reader.scopedRead(row, signal, (scoped) =>
      extendInputs(
        initial,
        reader.transcript.value?.nextCursor ?? null,
        (cursor, pageSignal) => source.readTranscript(row, { archived: archivedView, cursor }, pageSignal),
        scoped,
      ),
    )
  }
  async function inspectDeletion(signal: AbortSignal) {
    const row = managedRow.value
    const current = () =>
      row &&
      options.canDelete() &&
      options.identityCurrent(signal) &&
      options.lifecycleScopeAvailable(row) &&
      managedRow.value &&
      sessionRefKey(managedRow.value) === sessionRefKey(row)
    if (!row || !current()) throw new Error('会话或连接已变化。')
    const result = await source.readDeleteDiagnostics(row, archived.value, signal)
    if (!current()) throw new Error('会话或连接已变化。')
    return result
  }
  return {
    async readTerminalEndpoint(signal: AbortSignal) {
      const scope = options.terminal.value
      if (!scope || signal.aborted) throw sessionChanged()
      return source.readResumeEndpoint(scope, signal)
    },
    readModels: settings(source.readModels.bind(source)),
    readProfiles: settings(source.readProfiles.bind(source)),
    loadInputHistory,
    inspectDeletion,
  }
}
