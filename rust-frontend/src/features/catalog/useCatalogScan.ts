import { computed, onScopeDispose, ref, type Ref } from 'vue'
import type { EnvironmentCatalogResult } from '../../domain/environment'
import type { EnvironmentScope } from '../../domain/scope'
import type { CatalogSource } from '../../ports/catalog'

type Options = {
  catalog: Readonly<Ref<EnvironmentCatalogResult[]>>
  selectedEnvironment: Readonly<Ref<string>>
  archived: Readonly<Ref<boolean>>
  refreshing: Readonly<Ref<boolean>>
  refresh(): Promise<unknown>
  source: Pick<CatalogSource, 'scanCatalog'>
  currentRowScope(scope: EnvironmentScope): boolean
  identityCurrent(): boolean
  writeReady(): boolean
}

export function useCatalogScan(options: Options) {
  const {
    catalog,
    selectedEnvironment,
    archived,
    refreshing,
    refresh,
    source,
    currentRowScope,
    identityCurrent,
    writeReady,
  } = options
  const scanning = ref(false)
  const scanResult = ref<'complete' | 'incomplete' | null>(null)
  let scanTimer = 0
  onScopeDispose(() => clearTimeout(scanTimer))
  const scanScopes = computed(() =>
    catalog.value.flatMap((result) =>
      result.kind === 'ready' &&
      (!selectedEnvironment.value || result.page.target === selectedEnvironment.value) &&
      currentRowScope(result.page)
        ? [result.page]
        : [],
    ),
  )
  const scanDisabled = computed(
    () => scanning.value || (archived.value ? refreshing.value : !scanScopes.value.length),
  )
  async function scan() {
    if (scanDisabled.value) return
    if (archived.value) {
      await refresh()
      return
    }
    const scopes = scanScopes.value
    if (!scopes.length) return
    scanning.value = true
    clearTimeout(scanTimer)
    scanResult.value = null
    try {
      const results = await Promise.allSettled(
        scopes.map(async (scope) => {
          if (!writeReady() || !currentRowScope(scope)) throw new Error('当前登录或连接已变化。')
          await source.scanCatalog(scope)
        }),
      )
      if (!identityCurrent()) return
      // A device may disconnect or rotate while a slower peer finishes.
      // Check the original batch, regardless of the current display filter.
      const complete =
        results.every((result) => result.status === 'fulfilled') && scopes.every(currentRowScope)
      scanResult.value = complete ? 'complete' : 'incomplete'
      if (complete) {
        scanTimer = window.setTimeout(() => {
          scanResult.value = null
        }, 3000)
      }
      await refresh()
    } finally {
      scanning.value = false
    }
  }

  return { scanScopes, scanDisabled, scanning, scanResult, scan }
}
