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
