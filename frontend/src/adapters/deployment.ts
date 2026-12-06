import type { DeploymentMode } from '../domain/scope'

export class DeploymentIncompatible extends Error {
  constructor() {
    super('无法识别部署或 API 版本不兼容，请重新检测。')
  }
}

type Deployment = { mode: DeploymentMode; combined?: boolean; sharedLogin?: boolean }

async function readMarker(path: string, signal: AbortSignal, credentials: RequestCredentials = 'omit') {
  const response = await fetch(path, { credentials, cache: 'no-store', signal })
  if (response.status === 404) return null
  if ([502, 503, 504].includes(response.status)) throw new Error('运行模式暂不可用')
  if (!response.ok || !response.headers.get('content-type')?.includes('application/json'))
    throw new DeploymentIncompatible()
  try {
    const value: unknown = await response.json()
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error()
    return value as Record<string, unknown>
  } catch {
    throw new DeploymentIncompatible()
  }
}
export async function discoverDeployment(signal: AbortSignal): Promise<Deployment> {
  const marker = await readMarker('/api/deployment', signal, 'same-origin')
  if (marker) {
    if (marker.mode === 'local' && marker.apiVersion === 1) {
      const combined = Array.isArray(marker.modes) && marker.modes.includes('central')
      return {
        mode: combined ? 'central' : 'local',
        combined,
        ...(combined && marker.sharedLogin === true ? { sharedLogin: true } : {}),
      }
    }
    if (marker.mode === 'central' && marker.apiVersion === 2) return { mode: 'central' }
    throw new DeploymentIncompatible()
  }
  const central = await readMarker('/api/v2/deployment', signal)
  if (central) {
    if (central.mode === 'central' && central.apiVersion === 2) return { mode: 'central' }
    throw new DeploymentIncompatible()
  }
  const health = await readMarker('/api/health', signal)
  const session = await readMarker('/api/v1/auth/session', signal)
  if (
    health?.service === 'codex-rc' &&
    health.status === 'ok' &&
    session?.authenticated === false &&
    (session.authMode === 'token' || session.authMode === 'ssh')
  )
    return { mode: 'local' }
  throw new DeploymentIncompatible()
}

// Capability discovery must not consult the browser's default login cookie.
export async function supportsAccountTabs(signal: AbortSignal) {
  const session = await readMarker('/api/v2/auth/session?capabilities=tab-sessions', signal)
  // Do not turn a missing/malformed or accidentally authenticated capability
  // response into permission to use the browser's default account.
  if (
    !session ||
    session.authenticated !== false ||
    (session.tabSessions !== undefined && typeof session.tabSessions !== 'boolean')
  )
    throw new DeploymentIncompatible()
  return session.tabSessions === true
}
