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

export type ReadingMark = { message: string; offset: number; pages: number }
type Bookmark = ReadingMark & { id: string; epoch: string; account: string | null; revision?: number }
const positions = 'codexRcReadingPositions'

function bookmarks(): Bookmark[] {
  const list = history.state?.[positions]
  return Array.isArray(list) ? list.slice(0, 32).filter((entry) => entry && typeof entry.id === 'string') : []
}
function store(list: Bookmark[]) {
  try {
    history.replaceState({ ...history.state, [positions]: list }, '')
  } catch {
    // History state is optional in restricted browser contexts.
  }
}
export function clearReadingPositions() {
  if (history.state?.[positions]) store([])
}
export function readingPositions(
  identity: ViewIdentity,
  account: (scope: SessionRef) => string | null,
  revision: (scope: SessionRef) => number | undefined,
) {
  const id = (scope: SessionRef, archived: boolean) =>
    JSON.stringify([owner(identity), scope.target, scope.threadId, archived])
  return {
    read(scope: SessionRef, archived: boolean) {
      const key = id(scope, archived)
      const entry = bookmarks().find((item) => item.id === key)
      if (
        !entry ||
        typeof entry.message !== 'string' ||
        !Number.isFinite(entry.offset) ||
        !Number.isSafeInteger(entry.pages) ||
        entry.pages < 1
      )
        return
      const current = account(scope)
      if (entry.account && current && entry.account !== current) return
      if (
        entry.epoch === scope.epoch ||
        (current &&
          entry.account === current &&
          Number.isSafeInteger(entry.revision) &&
          entry.revision === revision(scope))
      )
        return entry
    },
    write(scope: SessionRef, archived: boolean, mark: ReadingMark | null) {
      const key = id(scope, archived)
      const list = bookmarks().filter((item) => item.id !== key)
      if (mark)
        list.unshift({
          ...mark,
          id: key,
          epoch: scope.epoch,
          account: account(scope),
          revision: revision(scope),
        })
      store(list.slice(0, 32))
    },
  }
}
