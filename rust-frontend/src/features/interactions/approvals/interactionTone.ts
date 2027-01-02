import type { Pending } from '../../../domain/session'

export type InteractionTone = 'ordinary' | 'permission' | 'danger'

function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null
}

// Color reflects explicit request kind/scope, not a claim that a shell command
// is harmless. Don't infer permissions by searching arbitrary command text.
function broadPath(value: unknown): boolean {
  if (typeof value === 'string') {
    if (!value.trim()) return false
    const path = value.trim().replace(/\/+$/, '') || '/'
    return (
      [
        '/',
        '*',
        '**',
        '/*',
        '/**',
        '~',
        '~/*',
        '~/**',
        '$HOME',
        '/home',
        '/root',
        '/etc',
        '/usr',
        '/var',
        '/boot',
        '/dev',
        '/proc',
        '/sys',
        '/opt',
      ].includes(path) ||
      /^\/(etc|root|usr|boot|dev|proc|sys)(\/|$)/.test(path) ||
      /^\/home\/[^/]+(?:\/\*\*)?$/.test(path) ||
      /^\/(?:\*|\*\*)(?:\/|$)/.test(path)
    )
  }
  const p = record(value)
  if (!p) return false
  if (p.type === 'special') return record(p.value)?.kind === 'root'
  if (p.type === 'path') return broadPath(p.path)
  if (p.type === 'glob_pattern') return broadPath(p.pattern)
  return false
}

export function interactionTone(request?: Pending): InteractionTone {
  if (!request) return 'ordinary'
  if (request.contextIncomplete || request.approvalKind === 'writeStdin') return 'danger'
  const permissions = record(request.permissions)
  const fs = record(permissions?.fileSystem)
  const entries = Array.isArray(fs?.entries) ? fs.entries : []
  const paths = [...(Array.isArray(fs?.read) ? fs.read : []), ...(Array.isArray(fs?.write) ? fs.write : [])]
  if (
    broadPath(request.grantRoot) ||
    paths.some(broadPath) ||
    entries.some((entry) => {
      const e = record(entry)
      return !!e && (e.access === 'read' || e.access === 'write') && broadPath(e.path)
    })
  )
    return 'danger'
  if (
    request.method === 'mcpServer/elicitation/request' ||
    request.method === 'item/permissions/requestApproval' ||
    request.method === 'item/fileChange/requestApproval' ||
    request.approvalKind === 'humanCommand' ||
    request.networkContext ||
    (permissions &&
      Object.values(permissions).some(
        (value) => value != null && (typeof value !== 'object' || Object.keys(value).length > 0),
      )) ||
    request.grantRoot
  )
    return 'permission'
  return 'ordinary'
}
