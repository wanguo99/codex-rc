import type { ThreadSummary } from './types'
import { compareDirectories, compareGroups, type SortMode } from './sessionSorting'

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
export function legacyDirectoryPath(cwd: string) {
  if (!cwd || !cwd.trim()) return ''
  return cwd.replace(/\/+/g, '/').replace(/\/+$/g, '') || '/'
}
export function directoryPath(cwd: string) {
  // A drive-qualified path is unambiguous among the absolute paths returned
  // by the catalog. A POSIX path can contain a literal backslash.
  if (!/^[A-Za-z]:[\\/]/.test(cwd)) return legacyDirectoryPath(cwd)
  const path = cwd.replace(/[\\/]+/g, '\\').replace(/\\+$/g, '')
  return path.length === 2 ? path + '\\' : path
}
export function directoryName(cwd: string) {
  const path = directoryPath(cwd)
  if (/^[A-Za-z]:\\$/.test(path)) return path
  const separator = /^[A-Za-z]:\\/.test(path) ? '\\' : '/'
  return path.slice(path.lastIndexOf(separator) + 1) || cwd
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

export function directoryGroups(threads: ThreadSummary[]): DirectoryGroup[] {
  const paths = [...new Set(threads.map((thread) => directoryPath(thread.cwd)))]
  return paths
    .sort(compareDirectories)
    .map((path) => ({ id: directoryId(path), path, label: path || '未知目录' }))
}

// The input is already sorted by attention, pin/manual order and last input.
// Group priority and time are computed independently of the within-group pin/manual order.
export function buildSessionSections(
  threads: ThreadSummary[],
  directories: DirectoryGroup[],
  grouped: boolean,
  sort: SortMode,
  inputTime: (thread: ThreadSummary) => number,
  messageTime: (thread: ThreadSummary) => number | null | undefined,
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
  return folders
    .filter((folder) => folder.threads.length)
    .sort(
      (a, b) =>
        Number(b.threads.some((thread) => thread.needsAttention)) -
          Number(a.threads.some((thread) => thread.needsAttention)) ||
        compareGroups(
          { path: a.path, items: a.threads },
          { path: b.path, items: b.threads },
          sort,
          (t) => t,
          inputTime,
          messageTime,
        ),
    )
}
