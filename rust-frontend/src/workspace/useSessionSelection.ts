import { watch, type Ref } from 'vue'
import type { CatalogPage } from '../domain/environment'
import type { RecoveryPort } from '../ports/recovery'
import type { EnvironmentScope, EnvironmentVersions, SessionRef } from '../domain/scope'
import type { CatalogSource } from '../ports/catalog'
import {
  rowKey,
  type SessionRowRef,
  type useScopedPreferences,
  type useSessionCatalog,
} from '../features/catalog'
import { clearOpenSession, readOpenSession, saveOpenSession } from '../shared/browser/openSessionHistory'
import { ApiError } from '../shared/requestFailure'
import type { useTranscriptReader } from './transcriptStore'

type CatalogBinding = {
  versions: Readonly<Ref<EnvironmentVersions | null>>
  current: Readonly<Ref<SessionRowRef | undefined>>
  managedRow: Readonly<Ref<SessionRef | null | undefined>>
  releaseNote: Readonly<Ref<string>>
  closeManagement(): void
  showToast(message: string): void
  consume(target: string): boolean
  refreshSelected(): void
}

type Selection = {
  source: Pick<CatalogSource, 'readCatalogPage'> & { recovery: Pick<RecoveryPort, 'confirmReadConnection'> }
  projection: Pick<ReturnType<typeof useSessionCatalog>, 'currentRowScope' | 'restoreRow' | 'restoredRow'>
  prefs: Pick<ReturnType<typeof useScopedPreferences>, 'accountScope' | 'loaded' | 'pull'>
  reader: Pick<ReturnType<typeof useTranscriptReader>, 'selected' | 'reset' | 'load'>
  runtime: { readonly active: boolean }
  fullscreen: Ref<boolean>
  archived: Readonly<Ref<boolean>>
  targetRevision(scope: EnvironmentScope): number | undefined
  identityCurrent(signal: AbortSignal): boolean
  denyDirectory(scope: SessionRef): void
  report(cause: unknown): void
  showList(): void
  showChat(): void
  backToList(): void
}

// Read the locator once to choose the initial catalog. Only bind the
// watchers when that catalog's reader and navigation are both available.
export function useSessionSelection(identity: Parameters<typeof readOpenSession>[0]) {
  let rememberedSession = readOpenSession(identity)
  function dismissOpenSession() {
    rememberedSession = null
    clearOpenSession()
  }

  function bindSelection(options: Selection) {
    const {
      source,
      projection,
      prefs,
      reader,
      runtime,
      fullscreen,
      archived,
      targetRevision,
      identityCurrent,
      report,
      showList,
      showChat,
      backToList,
    } = options
    const { currentRowScope, restoreRow, restoredRow } = projection
    const { selected } = reader
    function saveLayout(scope: SessionRef) {
      saveOpenSession(identity, scope, archived.value, {
        account: prefs.accountScope(scope),
        revision: targetRevision(scope),
        fullscreen: fullscreen.value,
      })
    }
    watch(
      [
        fullscreen,
        () => selected.value && prefs.accountScope(selected.value),
        () => selected.value && targetRevision(selected.value),
      ],
      () => {
        const scope = selected.value
        if (!scope || rememberedSession || !runtime.active) return
        const saved = readOpenSession(identity)
        if (saved && rowKey(saved) === rowKey(scope)) saveLayout(scope)
      },
    )
    function resetForReconnect() {
      const saved = readOpenSession(identity)
      if (saved && selected.value && rowKey(saved) === rowKey(selected.value)) rememberedSession = saved
      reader.reset()
    }
    function open(ref: SessionRef, keep = false) {
      if (!keep) {
        rememberedSession = null
        if (restoredRow.value && rowKey(restoredRow.value) !== rowKey(ref)) restoredRow.value = null
        showChat()
        saveLayout(ref)
      }
      return reader.load(ref, keep ? 'latest' : 'open')
    }
    watch(selected, (scope) => {
      if (!scope && runtime.active) {
        restoredRow.value = null
        if (!rememberedSession) backToList()
        else showList()
      }
    })
    function locateSaved(
      ref: SessionRef,
      archived: boolean,
      signal: AbortSignal,
      current: () => boolean,
      savedAccount?: string | null,
    ) {
      // A locator reads the same target directory as ordinary paging. Only
      // its still-current account and configuration may withdraw access.
      const account = prefs.accountScope(ref)
      const revision = targetRevision(ref)
      // The first preference GET and the exact history search can race. A
      // verified match of the saved account is not a change of binding.
      // A previously loaded temporary account must still invalidate the search.
      const initial = !prefs.loaded(ref) && savedAccount
      const valid = () =>
        current() &&
        identityCurrent(signal) &&
        currentRowScope(ref) &&
        (account === prefs.accountScope(ref) || (!!initial && initial === prefs.accountScope(ref))) &&
        revision === targetRevision(ref)
      return restoreRow(
        ref,
        () => source.readCatalogPage(ref, { search: ref.threadId, archived }, null, signal),
        valid,
      ).catch((error) => {
        if (!valid()) return
        if (!(error instanceof ApiError && [403, 404].includes(error.status))) throw error
        if (rememberedSession?.target === ref.target) dismissOpenSession()
        options.denyDirectory(ref)
      })
    }
    async function restoreOpenSession(scope: EnvironmentScope, signal: AbortSignal) {
      const locator = rememberedSession
      if (!locator || locator.target !== scope.target) return
      const current = () => rememberedSession === locator && identityCurrent(signal) && currentRowScope(scope)
      // A cross-epoch preference read can outlive its page. An expired
      // lookup cannot discard the locator, even if the account differs.
      if (!current()) return
      const matches = () =>
        scope.epoch === locator.epoch ||
        (locator.account &&
          prefs.accountScope(scope) === locator.account &&
          Number.isSafeInteger(locator.revision) &&
          locator.revision === targetRevision(scope))
      if (scope.epoch !== locator.epoch && !prefs.loaded(scope)) return
      if (!matches()) return dismissOpenSession()
      const saved = { ...locator, epoch: scope.epoch }
      try {
        const row = await locateSaved(
          saved,
          saved.archived,
          signal,
          () => current() && !!matches(),
          locator.revision === targetRevision(scope) ? locator.account : null,
        )
        if (!current() || !matches()) return
        if (row === null) return dismissOpenSession()
        if (row) {
          void open(row)
          if (saved.fullscreen) fullscreen.value = true
        }
      } catch (e) {
        if (current() && matches()) report(e)
      }
    }

    function sameSelection(scope: SessionRef) {
      return runtime.active && !!selected.value && rowKey(selected.value) === rowKey(scope) && !archived.value
    }

    // Mount after session management is ready so a release can be tracked
    // without granting the detached row access to the current reader.
    function bindCatalog({
      versions,
      current,
      managedRow,
      releaseNote,
      closeManagement,
      showToast,
      consume,
      refreshSelected,
    }: CatalogBinding) {
      const pull = (page: CatalogPage) =>
        prefs.pull(page, versions.value?.[page.target]?.preferencesRevision ?? 0)
      // Active and history pages share a per-target refresh signal. A duplicate
      // pull returns immediately, so retain the original read for cross-epoch restoration.
      const activeReads = new WeakMap<AbortSignal, ReturnType<typeof pull>>()
      // The live page may drop the selected row before its saved page arrives.
      // Keep only a locator during this gap, never the detached thread's authority.
      let waitingKey = ''
      let unloadedKey = ''
      watch([selected, archived, current, releaseNote], ([ref, cold, row, note]) => {
        if (!ref || cold || rowKey(ref) !== waitingKey) waitingKey = ''
        if (row || !ref || cold || rowKey(ref) !== unloadedKey) unloadedKey = ''
        if (!row) return
        if (note) {
          waitingKey = rowKey(row)
          if (restoredRow.value && restoredRow.value !== row) restoredRow.value = null
          return
        }
        if (!waitingKey || rowKey(row) !== waitingKey) return
        if (row.loaded === false) {
          if (managedRow.value && sameSelection(managedRow.value)) closeManagement()
          showToast('原会话已卸载，请点击「恢复会话」。')
        } else if (row.thread.attached) {
          showToast('会话未卸载，RC 已恢复监控。请在其他终端退出这条会话后重试。')
        } else return
        waitingKey = ''
      })

      return {
        clearLocator(scope: SessionRef) {
          if (sameSelection(scope)) waitingKey = unloadedKey = ''
          if (rememberedSession && rowKey(rememberedSession) === rowKey(scope)) dismissOpenSession()
        },
        unavailable(target: string) {
          if (selected.value?.target === target) resetForReconnect()
        },
        current,
        unloaded(prior: SessionRef) {
          unloadedKey = rowKey(prior)
          restoredRow.value = null
        },
        async onActive(activePage: CatalogPage, signal: AbortSignal) {
          const { target } = activePage
          const activePrefs = pull(activePage)
          activeReads.set(signal, activePrefs)
          if (
            rememberedSession?.target === target &&
            activePage.loadedIds.includes(rememberedSession.threadId)
          ) {
            if (rememberedSession.epoch !== activePage.epoch) await activePrefs
            await restoreOpenSession(activePage, signal)
            return selected.value ? rowKey(selected.value) : null
          }

          return null
        },
        async onReady(
          page: CatalogPage,
          signal: AbortSignal,
          earlySelection: string | null,
          currentRefresh: () => boolean,
          reportHistory: (error: unknown) => void,
        ) {
          const { target } = page
          const before = selected.value
          const pagePrefs = pull(page)
          source.recovery.confirmReadConnection()
          if (consume(target)) return
          // Only the selected target's own authorized page/index is needed to
          // restore its history. A slow peer cannot hold this operation open.
          if (rememberedSession?.target === target) {
            if (rememberedSession.epoch !== page.epoch)
              await Promise.all([activeReads.get(signal), pagePrefs])
            await restoreOpenSession(page, signal)
          }
          if (
            before?.target === target &&
            before.epoch === page.epoch &&
            !current.value &&
            (waitingKey || unloadedKey)
          ) {
            // A long-running session can fall well beyond the first saved page
            // the moment it leaves the active list. Read just that original ID.
            // Keep the locator across transient errors so the next ordinary
            // directory refresh can retry. Never carry it to another selection.
            const valid = () =>
              currentRefresh() && sameSelection(before) && (waitingKey || unloadedKey) === rowKey(before)
            try {
              const row = await locateSaved(before, false, signal, valid)
              if (row === null && valid()) waitingKey = unloadedKey = ''
            } catch (error) {
              if (valid()) reportHistory(error)
            }
          }
          if (!currentRefresh()) return
          if (
            before?.target === target &&
            selected.value &&
            rowKey(selected.value) === rowKey(before) &&
            rowKey(before) !== earlySelection
          ) {
            if (before.epoch !== page.epoch) reader.reset()
            else if (current.value) {
              if (archived.value) void open(before, true)
              refreshSelected()
            }
          }
        },
      }
    }
    return { open, saveLayout, resetForReconnect, sameSelection, bindCatalog, restoreOpenSession }
  }

  return { bindSelection, dismissOpenSession, pendingSession: () => rememberedSession }
}
