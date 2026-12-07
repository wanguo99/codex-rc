import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'
import type { Appearance } from '../appearance'
import { filterAndSortRows, sections, sectionKey, type Filter, type Section } from '../domain/catalog'
import type { CatalogQuery, EnvironmentSummary } from '../domain/environment'
import type { Organization } from '../domain/preferences'
import { scopeKey } from '../domain/scope'
import { compareDirectories, type SortMode } from '../sessionSorting'
import { useSessionFilters, type SessionFilterGroup } from '../sessionFilters'
import { customTags, matchesTag } from '../sessionTags'
import { directoryPath } from '../sessionGroups'
import { rowKey, type SessionRowRef as Row } from './sessionCatalogStore'

type Options = {
  appearance: Ref<Appearance>
  collapsed: Ref<Set<string>>
  environments: Ref<EnvironmentSummary[]>
  refs: Readonly<Ref<Row[]>>
  initialArchived: boolean
  environmentLabels: boolean
  preference: (row: Row) => Organization
  inputTime: (row: Row) => number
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
    tag: tagFilter,
    selection: filterSelection,
  } = sessionFilters
  const sort = computed<SortMode>({
    get: () => appearance.value.sessionSort,
    set: (value) => (appearance.value.sessionSort = value),
  })
  const view = computed<Appearance['sessionLayout']>({
    get: () =>
      filter.value === 'attention' || filter.value === 'loaded' ? 'flat' : appearance.value.sessionLayout,
    set: (value) => {
      appearance.value.sessionLayout = value
      if (appearance.value.sessionSort === 'recent' || appearance.value.sessionSort === 'directory')
        sort.value = value === 'directory' ? 'directory' : 'recent'
    },
  })
  function sectionFoldKeys(group: Section<unknown>) {
    const key = sectionKey(group.id)
    return [key]
  }
  function isCollapsed(group: Section<unknown>) {
    return sectionFoldKeys(group).some((key) => collapsed.value.has(key))
  }
  function toggleSection(group: Section<unknown>) {
    const keys = sectionFoldKeys(group)
    if (keys.some((key) => collapsed.value.has(key))) for (const key of keys) collapsed.value.delete(key)
    else collapsed.value.add(keys[0])
  }
  const list = ref<HTMLElement | null>(null)

  const archived = computed(() => filter.value === 'archived')
  const catalogQuery = computed<CatalogQuery>(() => ({ search: query.value, archived: archived.value }))
  const selectedEnvironment = computed(() => targetFilter.value || '')
  const tagOptions = computed(() => {
    const tags = new Map<string, string>()
    for (const row of refs.value) {
      if (selectedEnvironment.value && row.target !== selectedEnvironment.value) continue
      for (const tag of customTags(preference(row)))
        tags.set(
          JSON.stringify([row.target, tag.id]),
          (options.environmentLabels ? row.label + ' · ' : '') + tag.label,
        )
    }
    return [...tags].map(([id, label]) => ({ id, label }))
  })
  function tagMatches(row: Row) {
    if (!tagFilter.value) return true
    if (tagFilter.value === 'untagged') return matchesTag(preference(row), row.threadId, 'untagged')
    const [target, tag] = JSON.parse(tagFilter.value) as [string, string]
    return row.target === target && matchesTag(preference(row), row.threadId, 'tag:' + tag)
  }
  const visibleRows = computed(() =>
    filterAndSortRows(
      refs.value.filter(
        (row) =>
          tagMatches(row) &&
          (!directoryFilter.value || directoryPath(row.thread.cwd) === directoryFilter.value),
      ),
      filter.value,
      selectedEnvironment.value,
      preference,
      inputTime,
      sort.value,
    ),
  )
  const groups = computed(() => sections(visibleRows.value, view.value, sort.value, inputTime))
  const reorderPeers = computed(() => {
    const peers = new Map<string, Row[]>()
    for (const group of groups.value) {
      const tiers = new Map<string, Row[]>()
      for (const row of group.rows) {
        if (row.thread.needsAttention) continue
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
  const directories = computed(() =>
    [
      ...new Set(
        refs.value
          .filter((row) => !selectedEnvironment.value || row.target === selectedEnvironment.value)
          .map((row) => directoryPath(row.thread.cwd))
          .filter(Boolean),
      ),
    ].sort(compareDirectories),
  )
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
        { value: 'loaded', label: '活跃会话' },
        { value: 'active', label: '运行中' },
        { value: 'idle', label: '空闲' },
        { value: 'unloaded', label: '未加载' },
        { value: 'attached', label: '已连接' },
        { value: 'pinned', label: '已置顶' },
        { value: 'todo', label: '待办' },
        { value: 'hidden', label: '已隐藏' },
        { value: 'unread', label: '未读' },
        { value: 'error', label: '异常' },
        { value: 'source-cli', label: 'CLI' },
        { value: 'source-other', label: '其他来源' },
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
    {
      kind: 'tag',
      label: '标签',
      options: [
        { value: '', label: '全部' },
        { value: 'untagged', label: '无标签' },
        ...tagOptions.value.map((tag) => ({ value: tag.id, label: tag.label })),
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
    return !!row.thread.lastAgentVersion && preference(row).seen[row.threadId] !== row.thread.lastAgentVersion
  }

  onScopeDispose(() => clearTimeout(searchTimer))
  return {
    search,
    query,
    sessionFilters,
    filter,
    targetFilter,
    directoryFilter,
    tagFilter,
    filterSelection,
    sort,
    view,
    list,
    archived,
    catalogQuery,
    selectedEnvironment,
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
