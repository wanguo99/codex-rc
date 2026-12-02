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

export function directoryGroups(threads: ThreadSummary[]): DirectoryGroup[] {
  const paths = [...new Set(threads.map((thread) => directoryPath(thread.cwd)))]
  const parts = new Map(paths.map((path) => [path, path.split('/').filter(Boolean)]))
  const byName = new Map<string, string[]>()
  for (const path of paths) {
    const name = parts.get(path)!.at(-1) ?? path
    const siblings = byName.get(name) ?? []
    siblings.push(path)
    byName.set(name, siblings)
  }
  const suffix = (path: string, depth: number) => parts.get(path)!.slice(-depth).join('/')
  return paths
    .sort((a, b) => Number(!a) - Number(!b) || a.localeCompare(b))
    .map((path) => {
      let label = path || '未知目录'
      if (path && path !== '/') {
        for (let depth = 1; depth <= parts.get(path)!.length; depth++) {
          const candidate = suffix(path, depth)
          if (
            byName
              .get(parts.get(path)!.at(-1)!)!
              .every((other) => other === path || suffix(other, depth) !== candidate)
          ) {
            label = candidate
            break
          }
        }
      }
      return { id: directoryId(path), path, label }
    })
}

// The input is already sorted by attention, pin/manual order and last input.
// A directory never changes position just because Codex produces an update.
export function buildSessionSections(
  threads: ThreadSummary[],
  directories: DirectoryGroup[],
  grouped: boolean,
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
  return folders.filter((folder) => folder.threads.length)
}
