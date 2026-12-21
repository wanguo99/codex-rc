// Shared catalog ordering. Only actual message timestamps participate in
// message-time ordering; tool updates and updatedAt are not message times.
export const SORT_OPTIONS = [
  { id: 'recent', label: '最近输入' },
  { id: 'oldest', label: '最早输入' },
  { id: 'message-recent', label: '最近消息' },
  { id: 'message-oldest', label: '最早消息' },
  { id: 'title-asc', label: '标题升序' },
  { id: 'title-desc', label: '标题降序' },
  { id: 'directory', label: '目录名称' },
  { id: 'manual', label: '手动排序' },
] as const
export type SortMode = (typeof SORT_OPTIONS)[number]['id']
export function isSortMode(value: unknown): value is SortMode {
  return SORT_OPTIONS.some((option) => option.id === value)
}

interface Sortable {
  title: string
  cwd: string
  lastMessageAt?: number | null
  initialCreatedAt?: number | null
}
const collator = new Intl.Collator('zh-CN', { numeric: true, sensitivity: 'base' })
export const compareNames = (a: string, b: string) => collator.compare(a, b) || (a < b ? -1 : a > b ? 1 : 0)
const normalize = (path: string) => (path.trim() ? path.replace(/\/+/g, '/').replace(/\/+$/g, '') || '/' : '')
const basename = (path: string) => path.split('/').filter(Boolean).at(-1) ?? path
export function compareDirectories(a: string, b: string) {
  const x = normalize(a),
    y = normalize(b)
  return Number(!x) - Number(!y) || compareNames(basename(x), basename(y)) || compareNames(x, y)
}
export function isKnownTime(value: number | null | undefined): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value > 0
}
function knownTime(value: number | null | undefined) {
  return isKnownTime(value) ? value : 0
}
export function compareTimes(a: number | null | undefined, b: number | null | undefined, oldest = false) {
  const x = knownTime(a),
    y = knownTime(b)
  return Number(Boolean(y)) - Number(Boolean(x)) || (oldest ? x - y : y - x)
}
function compareTitles(a: string, b: string, descending: boolean) {
  return Number(!a.trim()) - Number(!b.trim()) || (descending ? compareNames(b, a) : compareNames(a, b))
}
// A confirmed empty thread has no message clock. Use its creation time for
// recent ordering only, without presenting it as input or message activity.
function orderTime(mode: SortMode, thread: Sortable, time: number | null | undefined) {
  return (mode === 'recent' || mode === 'message-recent') && isKnownTime(thread.initialCreatedAt)
    ? thread.initialCreatedAt
    : time
}
export function compareThreads<T>(
  a: T,
  b: T,
  mode: SortMode,
  thread: (item: T) => Sortable,
  inputTime: (item: T) => number,
  messageTime: (item: T) => number | null | undefined = (item) => thread(item).lastMessageAt,
): number {
  const stamp = (item: T) =>
    orderTime(mode, thread(item), mode.startsWith('message-') ? messageTime(item) : inputTime(item))
  switch (mode) {
    case 'directory':
      return compareDirectories(thread(a).cwd, thread(b).cwd) || compareTimes(inputTime(a), inputTime(b))
    case 'title-asc':
    case 'title-desc':
      return compareTitles(thread(a).title, thread(b).title, mode === 'title-desc')
    default:
      return compareTimes(stamp(a), stamp(b), mode === 'oldest' || mode === 'message-oldest')
  }
}
// A group's key is its earliest/latest known timestamp or first title in the
// selected direction, independently of pin/manual ordering inside the group.
export function compareGroups<T>(
  a: { path: string; items: T[] },
  b: { path: string; items: T[] },
  mode: SortMode,
  thread: (item: T) => Sortable,
  inputTime: (item: T) => number,
  messageTime: (item: T) => number | null | undefined = (item) => thread(item).lastMessageAt,
): number {
  const directory = compareDirectories(a.path, b.path)
  if (mode === 'directory') return directory
  if (mode === 'title-asc' || mode === 'title-desc') {
    const descending = mode === 'title-desc'
    const firstTitle = (items: T[]) =>
      items.reduce((best, item) => {
        const title = thread(item).title
        return compareTitles(title, best, descending) < 0 ? title : best
      }, '')
    return compareTitles(firstTitle(a.items), firstTitle(b.items), descending) || directory
  }
  const oldest = mode === 'oldest' || mode === 'message-oldest'
  const stamp = (items: T[]) =>
    items.reduce((best, item) => {
      const value = knownTime(
        orderTime(mode, thread(item), mode.startsWith('message-') ? messageTime(item) : inputTime(item)),
      )
      return value && (!best || (oldest ? value < best : value > best)) ? value : best
    }, 0)
  return compareTimes(stamp(a.items), stamp(b.items), oldest) || directory
}
export const isAbnormal = (status: string | null | undefined) =>
  !['active', 'idle', 'notLoaded'].includes(status ?? '')
