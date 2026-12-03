import type { ThreadSummary } from './types'

export interface DirectoryGroup {
  id: string
  path: string
  label: string
}
export interface SessionSection extends DirectoryGroup {
  kind: 'folder' | 'flat'
  threads: ThreadSummary[]
}

// Like the CLI's Directory grouping, use the complete cwd as identity, not
// its basename. Do not resolve symlinks or interpret paths on the browser host.
export function directoryPath(cwd: string) {
  if (!cwd || !cwd.trim()) return ''
  return cwd.replace(/\/+/g, '/').replace(/\/+$/g, '') || '/'
}
export function directoryId(cwd: string) {
  return 'cwd:' + directoryPath(cwd)
}

// Only local folding preferences need a durable key. Keep raw cwd out of
// browser storage; the full directory ID remains the in-memory grouping key.
export function collapseKey(id: string) {
  let hash = 0xcbf29ce484222325n
  for (const char of id) {
    hash ^= BigInt(char.codePointAt(0)!)
    hash = BigInt.asUintN(64, hash * 0x100000001b3n)
  }
  return 'cwd:' + hash.toString(16).padStart(16, '0')
}

function directoryName(path: string) {
  return path.split('/').filter(Boolean).at(-1) ?? path
}

const nameOrder = new Intl.Collator('zh-CN', { numeric: true, sensitivity: 'base' })

export function directoryGroups(threads: ThreadSummary[]): DirectoryGroup[] {
  const paths = [...new Set(threads.map((thread) => directoryPath(thread.cwd)))]
  return paths
    .sort(
      (a, b) =>
        Number(!a) - Number(!b) ||
        nameOrder.compare(directoryName(a), directoryName(b)) ||
        nameOrder.compare(a, b) ||
        (a < b ? -1 : a > b ? 1 : 0),
    )
    .map((path) => ({ id: directoryId(path), path, label: path || '未知目录' }))
}

// The input is already sorted by attention, pin/manual order and last input.
// Group priority and time are computed independently of the within-group pin/manual order.
export function buildSessionSections(
  threads: ThreadSummary[],
  directories: DirectoryGroup[],
  grouped: boolean,
  sort: 'recent' | 'oldest',
  inputTime: (thread: ThreadSummary) => number,
): SessionSection[] {
  if (!threads.length) return []
  if (!grouped) return [{ id: 'view', path: '', label: '', kind: 'flat', threads }]
  const folders = directories.map((directory): SessionSection => ({
    ...directory,
    kind: 'folder',
    threads: [],
  }))
  const byId = new Map(folders.map((folder) => [folder.id, folder]))
  for (const thread of threads) byId.get(directoryId(thread.cwd))?.threads.push(thread)
  const ranked = folders
    .filter((folder) => folder.threads.length)
    .map((folder) => {
      const known = folder.threads.map(inputTime).filter((time) => Number.isFinite(time) && time > 0)
      const time = known.length ? (sort === 'recent' ? Math.max(...known) : Math.min(...known)) : 0
      return { folder, time, attention: folder.threads.some((thread) => thread.needsAttention) }
    })
  // Stable directory-name ordering is the tie breaker, and unknown time stays
  // last in either direction. Output/tool events do not participate.
  return ranked
    .sort(
      (a, b) =>
        Number(b.attention) - Number(a.attention) ||
        Number(!a.folder.path) - Number(!b.folder.path) ||
        Number(Boolean(b.time)) - Number(Boolean(a.time)) ||
        (sort === 'recent' ? b.time - a.time : a.time - b.time),
    )
    .map((entry) => entry.folder)
}
