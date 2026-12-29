import type { IdentityContext } from './domain/scope'

// These v1 browser formats predate the single service. Keep their namespace and
// field order so upgrades retain pending writes, history, layout and logout locks.
const namespace = 'central'
type Owner = Pick<IdentityContext, 'principalId' | 'workspaceId' | 'deviceId'>

export function operationStorageKey(owner: Owner, kind: 'command' | 'lifecycle') {
  const prefix = kind === 'command' ? 'codex-rc.unified.operations.' : 'codex-rc.lifecycle.'
  return prefix + JSON.stringify([namespace, owner.principalId, owner.workspaceId, owner.deviceId])
}

export function historyOwner(owner: Owner) {
  return JSON.stringify([namespace, owner.deviceId, owner.principalId, owner.workspaceId])
}

export function appearanceKeys(owner: Pick<Owner, 'principalId' | 'workspaceId'>) {
  const scope = JSON.stringify([namespace, owner.principalId, owner.workspaceId])
  return {
    key: 'codex-rc.workspace.appearance.v1:' + scope,
    claimedKey: 'codex-rc.workspace.appearance-migrated.v1:' + namespace,
  }
}

export const logoutKey = 'codex-rc.logout.v1.' + namespace
export const logoutRecord = (device: string) => JSON.stringify({ mode: namespace, device })
export function logoutDevice(value: unknown): string | null {
  if (!value || typeof value !== 'object') return null
  const { mode, device } = value as { mode?: unknown; device?: unknown }
  return mode === namespace && typeof device === 'string' && /^[a-zA-Z0-9:_-]{1,128}$/.test(device)
    ? device
    : null
}

// Logout only needs the history slot. Keep the synchronization coordinator
// in the authenticated workspace chunk.
export const readingPositionsKey = 'codexRcReadingPositions'
export const retiredReadingKey = 'codex-rc.retired-reading.v1'
export function clearRetiredReading() {
  try {
    sessionStorage.removeItem(retiredReadingKey)
  } catch {
    // Storage may be disabled even when History is available.
  }
}
export function storeReadingPositions(list: readonly unknown[]) {
  try {
    history.replaceState({ ...history.state, [readingPositionsKey]: list.slice(0, 32) }, '')
    return true
  } catch {
    // A browser may temporarily rate-limit replaceState.
    return false
  }
}
export function clearReadingPositions() {
  if (!history.state?.[readingPositionsKey] || storeReadingPositions([])) clearRetiredReading()
}
