import { computed, nextTick, onScopeDispose, ref, watch, type Ref } from 'vue'
import {
  filterRows,
  sortRows,
  sections,
  showsAttention,
  showsUnread,
  type Filter,
} from '../../domain/catalog'
import type { CatalogQuery, EnvironmentSummary } from '../../domain/environment'
import type { Organization } from '../../domain/preferences'
import type { SortMode } from '../../domain/sessionSorting'
import { useSessionFilters, type SessionFilterGroup } from './sessionFilters'
import { rowKey, type SessionRowRef as Row } from './sessionCatalogStore'
import { useSessionMessageTimes, type SessionTimeSource } from './sessionMessageTimes'
import { useSessionSearch, type SearchSource } from './sessionSearch'

type Options = {
  searchSource: SearchSource
  appearance: Ref<{ sessionSort: SortMode }>
  canNotify: (row: Row) => boolean
  environments: Ref<EnvironmentSummary[]>
  refs: Readonly<Ref<Row[]>>
  initialArchived: boolean
  preference: (row: Row) => Organization
  editable: (row: Row) => boolean
  manualRank: (row: Row) => number | undefined
  inputTime: (row: Row) => number
  timeSource: SessionTimeSource
}

/** List-only state: filtering, sorting, search and reorder candidates. */
export function useSessionList(options: Options) {
  const { appearance, environments, refs, initialArchived, inputTime } = options
  const preference = options.preference
  let searchTimer: ReturnType<typeof setTimeout> | undefined
  const search = ref('')
  const query = ref('')
  const sessionFilters = useSessionFilters<Filter>(initialArchived ? 'archived' : 'all', 'all')
  const { status: filter, device: targetFilter, selection: filterSelection } = sessionFilters
  const sort = computed<SortMode>({
    get: () => appearance.value.sessionSort,
    set: (value) => (appearance.value.sessionSort = value),
  })
  const list = ref<HTMLElement | null>(null)

  const archived = computed(() => filter.value === 'archived')
  const catalogQuery = computed<CatalogQuery>(() => ({ search: query.value, archived: archived.value }))
  const selectedEnvironment = computed(() => targetFilter.value || '')
  const candidates = computed(() =>
    filterRows(
      refs.value.map((row) => (options.canNotify(row) ? row : { ...row, muted: true })),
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
    forgetTarget: forgetSearch,
    reset,
  } = useSessionSearch(candidates, query, archived, options.searchSource)
  watch([search, query, archived, filterSelection], reset, { flush: 'sync' })
  const {
    timedRows,
    clockVisible,
    forgetTarget: forgetTimes,
  } = useSessionMessageTimes(filteredRows, archived, sort, options.timeSource)
  const visibleRows = computed(() =>
    sortRows(timedRows.value, preference, inputTime, sort.value, options.manualRank, options.editable),
  )
  const groups = computed(() => sections(visibleRows.value, preference))
  const reorderPeers = computed(() => {
    const peers = new Map<string, Row[]>()
    for (const group of groups.value) {
      const tier = group.rows.filter((row) => !showsAttention(row) && options.editable(row))
      for (const row of tier) peers.set(rowKey(row), tier)
    }
    return peers
  })
  const filterGroups = computed<SessionFilterGroup[]>(() => [
    {
      kind: 'device',
      label: '设备',
      options: [
        { value: '', label: '全部' },
        ...environments.value.map((env) => ({ value: env.target, label: env.label })),
      ],
    },
    {
      kind: 'status',
      label: '状态',
      options: [
        { value: 'all', label: '全部' },
        { value: 'attention', label: '待交互' },
        { value: 'loaded', label: '活跃会话' },
        { value: 'active', label: '运行中' },
        { value: 'unread', label: '未读' },
        { value: 'error', label: '异常' },
        { value: 'unloaded', label: '未加载' },
        { value: 'archived', label: '已归档' },
      ],
    },
  ])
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
  watch([sort, filterSelection], () => list.value?.scrollTo(0, 0))
  // A pending page may promote the row just after Escape restored its button.
  // Moving that DOM node blurs it. Never follow a replacement or steal focus.
  watch(visibleRows, async () => {
    const root = list.value
    if (!root) return
    const button = document.activeElement
    if (!(button instanceof HTMLButtonElement) || !root.contains(button)) return
    await nextTick()
    if (document.activeElement === document.body && root === list.value && root.contains(button))
      button.focus({ preventScroll: true })
  })
  function rowIsUnread(row: Row) {
    return showsUnread(row, preference(row))
  }

  onScopeDispose(() => clearTimeout(searchTimer))
  return {
    forgetTarget(target: string) {
      forgetSearch(target)
      forgetTimes(target)
    },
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
    filterSelection,
    sort,
    list,
    archived,
    catalogQuery,
    selectedEnvironment,
    clockVisible,
    visibleRows,
    groups,
    reorderPeers,
    filterGroups,
    clearSearch,
    submitSearch,
    rowIsUnread,
  }
}
