export function directoryPath(cwd: string) {
  // A drive-qualified path is unambiguous among the absolute paths returned
  // by the catalog. A POSIX path can contain a literal backslash.
  if (!cwd || !cwd.trim()) return ''
  if (!/^[A-Za-z]:[\\/]/.test(cwd)) return cwd.replace(/\/+/g, '/').replace(/\/+$/g, '') || '/'
  const path = cwd.replace(/[\\/]+/g, '\\').replace(/\\+$/g, '')
  return path.length === 2 ? path + '\\' : path
}
export function directoryName(cwd: string) {
  const path = directoryPath(cwd)
  if (/^[A-Za-z]:\\$/.test(path)) return path
  const separator = /^[A-Za-z]:\\/.test(path) ? '\\' : '/'
  return path.slice(path.lastIndexOf(separator) + 1) || path
}
