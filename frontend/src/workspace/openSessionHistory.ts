import type { DeploymentMode, SessionRef } from '../domain/scope'

type ViewIdentity = {
  mode: DeploymentMode
  deviceId: string
  principalId?: string | null
  workspaceId?: string | null
}
type Layout = { account: string | null; revision?: number; fullscreen: boolean }
type OpenSession = SessionRef & Layout & { archived: boolean }

const key = 'codexRcOpenSession'
const owner = (identity: ViewIdentity) =>
  JSON.stringify([identity.mode, identity.deviceId, identity.principalId, identity.workspaceId])

export function readOpenSession(identity: ViewIdentity): OpenSession | null {
  const saved = history.state?.[key]
  if (!saved) return null
  if (
    saved?.owner !== owner(identity) ||
    typeof saved.target !== 'string' ||
    !saved.target ||
    saved.target.length > 128 ||
    typeof saved.epoch !== 'string' ||
    !saved.epoch ||
    saved.epoch.length > 128 ||
    typeof saved.threadId !== 'string' ||
    !saved.threadId ||
    saved.threadId.length > 128 ||
    typeof saved.archived !== 'boolean'
  ) {
    clearOpenSession()
    return null
  }
  return {
    target: saved.target,
    epoch: saved.epoch,
    threadId: saved.threadId,
    archived: saved.archived,
    account: typeof saved.account === 'string' ? saved.account : null,
    revision: saved.revision,
    fullscreen: saved.fullscreen === true,
  }
}

export function saveOpenSession(
  identity: ViewIdentity,
  scope: SessionRef,
  archived: boolean,
  layout: Layout,
) {
  replace({
    ...layout,
    owner: owner(identity),
    target: scope.target,
    epoch: scope.epoch,
    threadId: scope.threadId,
    archived,
  })
}

export function clearOpenSession() {
  if (history.state?.[key]) replace(null)
}

function replace(value: (OpenSession & { owner: string }) | null) {
  try {
    history.replaceState({ ...history.state, [key]: value }, '')
  } catch {
    // Opening a chat still works when the browser restricts history updates.
  }
}
