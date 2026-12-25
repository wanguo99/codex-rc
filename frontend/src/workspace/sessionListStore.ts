import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'
import type { Appearance } from '../appearance'
import {
  filterRows,
  sortRows,
  sections,
  sectionKey,
  showsAttention,
  showsUnread,
  type Filter,
  type Section,
} from '../domain/catalog'
import type { CatalogQuery, EnvironmentSummary } from '../domain/environment'
import type { Organization } from '../domain/preferences'
import { scopeKey } from '../domain/scope'
import { compareDirectories, type SortMode } from '../sessionSorting'
import { useSessionFilters, type SessionFilterGroup } from '../sessionFilters'
import { directoryPath, legacyDirectoryPath } from '../sessionGroups'
import { rowKey, type SessionRowRef as Row } from './sessionCatalogStore'
import { useSessionMessageTimes, type SessionTimeSource } from './sessionMessageTimes'
import { useSessionSearch, type SearchSource } from './sessionSearch'

type Options = {
  searchSource: SearchSource
  appearance: Ref<Appearance>
  canNotify: (row: Row) => boolean
  refreshing?: Readonly<Ref<boolean>>
  collapsed: Ref<Set<string>>
  environments: Ref<EnvironmentSummary[]>
  refs: Readonly<Ref<Row[]>>
  initialArchived: boolean
  environmentLabels: boolean
  preference: (row: Row) => Organization
  inputTime: (row: Row) => number
  timeSource: SessionTimeSource
}

/** List-only state: filtering, layout, sorting, collapse, search and reorder candidates. */
export function useSessionList(options: Options) {
  const { appearance, collapsed, environments, refs, initialArchived, inputTime } = options
  const preference = options.preference
  let searchTimer: ReturnType<typeof setTimeout> | undefined
  const search = ref('')
  const query = ref('')
  const sessionFilters = useSessionFilters<Filter>(initialArchived ? 'archived' : 'all', 'all')
  const {
    status: filter,
    device: targetFilter,
    directory: directoryFilter,
    selection: filterSelection,
  } = sessionFilters
  const sort = computed<SortMode>({
    get: () => appearance.value.sessionSort,
    set: (value) => (appearance.value.sessionSort = value),
  })
  const view = computed<Appearance['sessionLayout']>({
    get: () =>
      query.value || filter.value === 'attention' || filter.value === 'loaded'
        ? 'flat'
        : appearance.value.sessionLayout,
    set: (value) => {
      appearance.value.sessionLayout = value
      if (appearance.value.sessionSort === 'recent' || appearance.value.sessionSort === 'directory')
        sort.value = value === 'directory' ? 'directory' : 'recent'
    },
  })
  function sectionFoldKeys(group: Section<Row>) {
    const keys = new Set([sectionKey(group.id)])
    if (group.target && !group.pinned)
      for (const row of group.rows) {
        const previous = legacyDirectoryPath(row.thread.cwd)
        if (previous !== group.cwd) keys.add(sectionKey(JSON.stringify([group.target, previous])))
      }
    return [...keys]
  }
  function isCollapsed(group: Section<Row>) {
    return sectionFoldKeys(group).some((key) => collapsed.value.has(key))
  }
  function toggleSection(group: Section<Row>) {
    const keys = sectionFoldKeys(group)
    if (keys.some((key) => collapsed.value.has(key))) for (const key of keys) collapsed.value.delete(key)
    else collapsed.value.add(keys[0])
  }
  const list = ref<HTMLElement | null>(null)

  const archived = computed(() => filter.value === 'archived')
  const catalogQuery = computed<CatalogQuery>(() => ({ search: query.value, archived: archived.value }))
  const selectedEnvironment = computed(() => targetFilter.value || '')
  const candidates = computed(() =>
    filterRows(
      refs.value
        .filter((row) => !directoryFilter.value || directoryPath(row.thread.cwd) === directoryFilter.value)
        .map((row) => (options.canNotify(row) ? row : { ...row, muted: true })),
      filter.value,
      selectedEnvironment.value,
      preference,
    ),
  )
  const {
    results: filteredRows,
    scans,
    busy: searchBusy,
    hasMore: moreMessages,
    scan: searchMessages,
    status: searchStatus,
    reset,
  } = useSessionSearch(candidates, query, archived, options.searchSource)
  watch([search, query, archived, filterSelection], reset, { flush: 'sync' })
  const { timedRows, clockVisible } = useSessionMessageTimes(filteredRows, archived, sort, options.timeSource)
  const visibleRows = computed(() => sortRows(timedRows.value, preference, inputTime, sort.value))
  const groups = computed(() => sections(visibleRows.value, view.value, sort.value, inputTime, preference))
  const reorderPeers = computed(() => {
    const peers = new Map<string, Row[]>()
    for (const group of groups.value) {
      const tiers = new Map<string, Row[]>()
      for (const row of group.rows) {
        if (showsAttention(row)) continue
        const key = JSON.stringify([scopeKey(row), preference(row).pins.includes(row.threadId)])
        const tier = tiers.get(key) ?? []
        tier.push(row)
        tiers.set(key, tier)
      }
      for (const tier of tiers.values()) {
        for (const row of tier) peers.set(rowKey(row), tier)
      }
    }
    return peers
  })
  const directories = computed(() => {
    const paths = new Set(
      refs.value
        .filter((row) => !selectedEnvironment.value || row.target === selectedEnvironment.value)
        .map((row) => directoryPath(row.thread.cwd))
        .filter(Boolean),
    )
    // A just-unloaded session can disappear between the live and history reads.
    // Keep the selected option until the full catalog can confirm its removal.
    if (options.refreshing?.value && directoryFilter.value) paths.add(directoryFilter.value)
    return [...paths].sort(compareDirectories)
  })
  const filterGroups = computed<SessionFilterGroup[]>(() => [
    ...(options.environmentLabels
      ? [
          {
            kind: 'device' as const,
            label: '设备',
            options: [
              { value: '', label: '全部' },
              ...environments.value.map((env) => ({ value: env.target, label: env.label })),
            ],
          },
        ]
      : []),
    {
      kind: 'status',
      label: '状态',
      options: [
        { value: 'all', label: '全部' },
        { value: 'attention', label: '待交互' },
        ...(filter.value === 'loaded' ? [{ value: 'loaded', label: '活跃会话' }] : []),
        { value: 'active', label: '运行中' },
        { value: 'unread', label: '未读' },
        { value: 'error', label: '异常' },
        { value: 'unloaded', label: '未加载' },
        { value: 'archived', label: '已归档' },
      ],
    },
    {
      kind: 'directory',
      label: '目录',
      options: [
        { value: '', label: '全部' },
        ...directories.value.map((directory) => ({ value: directory, label: directory })),
      ],
    },
  ])
  const allFolded = computed(() => groups.value.length > 0 && groups.value.every(isCollapsed))
  function toggleAllSections() {
    const fold = !allFolded.value
    for (const group of groups.value) {
      if (isCollapsed(group) !== fold) toggleSection(group)
    }
  }
  function clearSearch() {
    search.value = ''
    submitSearch()
  }
  function submitSearch() {
    clearTimeout(searchTimer)
    query.value = search.value.trim()
  }
  watch(search, () => {
    clearTimeout(searchTimer)
    searchTimer = setTimeout(submitSearch, 300)
  })
  watch([view, sort, filterSelection], () => list.value?.scrollTo(0, 0))
  watch(directories, (items) => {
    if (directoryFilter.value && !items.includes(directoryFilter.value)) directoryFilter.value = ''
  })
  function rowIsUnread(row: Row) {
    return showsUnread(row, preference(row))
  }

  onScopeDispose(() => clearTimeout(searchTimer))
  return {
    search,
    query,
    scans,
    searchBusy,
    moreMessages,
    searchMessages,
    searchStatus,
    sessionFilters,
    filter,
    targetFilter,
    directoryFilter,
    filterSelection,
    sort,
    view,
    list,
    archived,
    catalogQuery,
    selectedEnvironment,
    clockVisible,
    visibleRows,
    groups,
    reorderPeers,
    filterGroups,
    isCollapsed,
    toggleSection,
    allFolded,
    toggleAllSections,
    clearSearch,
    submitSearch,
    rowIsUnread,
  }
}
