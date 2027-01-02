import type { Deployment, DeploymentPort } from '../ports/deployment'

export class DeploymentIncompatible extends Error {
  constructor() {
    super('无法识别部署或 API 版本不兼容，请重新检测。')
  }
}

async function readMarker(path: string, signal: AbortSignal, credentials: RequestCredentials = 'omit') {
  const response = await fetch(path, { credentials, cache: 'no-store', signal })
  if (response.status === 404) return null
  if ([502, 503, 504].includes(response.status)) throw new Error('Codex RC 服务暂不可用')
  if (
    !response.ok ||
    response.headers.get('X-RC-Stub') === 'true' ||
    !response.headers.get('content-type')?.includes('application/json')
  )
    throw new DeploymentIncompatible()
  try {
    const value: unknown = await response.json()
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error()
    return value as Record<string, unknown>
  } catch (error) {
    // A deadline or a transport error can interrupt body consumption after headers arrived.
    signal.throwIfAborted()
    if (error instanceof TypeError) throw error
    throw new DeploymentIncompatible()
  }
}
export async function discoverDeployment(signal: AbortSignal): Promise<Deployment> {
  const marker = await readMarker('/api/v2/deployment', signal, 'same-origin')
  if (
    marker?.apiVersion === 2 &&
    !('mode' in marker) &&
    !('modes' in marker) &&
    (marker.sshTerminal === undefined || typeof marker.sshTerminal === 'boolean')
  ) {
    return { messageLimits: marker.messageLimits, sshTerminal: marker.sshTerminal === true }
  }
  throw new DeploymentIncompatible()
}

// Capability discovery must not consult the browser's default login cookie.
export async function supportsSharedLogin(signal: AbortSignal) {
  const session = await readMarker('/api/v2/auth/session?capabilities=browser-login', signal)
  // Do not turn a missing/malformed or accidentally authenticated capability
  // response into permission to use the browser's default account.
  if (
    !session ||
    session.authenticated !== false ||
    (session.sharedLogin !== undefined && typeof session.sharedLogin !== 'boolean')
  )
    throw new DeploymentIncompatible()
  return session.sharedLogin === true
}

export const probeDeployment: DeploymentPort = async (signal) => {
  const [deployment, shared] = await Promise.all([discoverDeployment(signal), supportsSharedLogin(signal)])
  if (!shared) throw new DeploymentIncompatible()
  return deployment
}
