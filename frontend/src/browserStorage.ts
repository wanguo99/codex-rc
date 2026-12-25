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
    foldedKey: 'codex-rc.workspace.folded.v1:' + scope,
    claimedKey: 'codex-rc.workspace.appearance-migrated.v1:' + namespace,
    layoutKey: 'codex-rc-central-layout-v1',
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
