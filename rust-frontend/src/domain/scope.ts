// These keys are confined to the authenticated workspace instance. The native
// IDs are preserved separately for the HTTP adapter.
export type EnvironmentRef = { target: string }
export type EnvironmentScope = EnvironmentRef & { epoch: string }
export type SessionRef = EnvironmentScope & { threadId: string }
export type SessionLink = EnvironmentRef & { threadId: string | null }
export type IdentityContext = Readonly<{
  principalId: string
  deviceId: string
  workspaceId: string | null
  generation: number
}>
export type EnvironmentVersions = Record<
  string,
  { epoch: string; revision: number; preferencesRevision?: number; catalogRevision?: number }
>

export const scopeKey = (scope: EnvironmentScope) => JSON.stringify([scope.target, scope.epoch])
export const sessionKey = (target: string, epoch: string, thread: string) =>
  JSON.stringify([target, epoch, thread])
export const sessionRefKey = (scope: SessionRef) => sessionKey(scope.target, scope.epoch, scope.threadId)
// Detach the identity from a reactive row without retaining its transcript,
// slot inventory or transport in a long-lived observation.
export const sessionRef = ({ target, epoch, threadId }: SessionRef): SessionRef => ({
  target,
  epoch,
  threadId,
})
// Local scope, session, draft and message-time keys are JSON tuples with
// the target first. Never use this for an identity key or external input.
export const scopeTarget = (key: string) => (JSON.parse(key) as [string, ...unknown[]])[0]
export const interactionKey = (ref: SessionRef, requestKey: string) =>
  JSON.stringify([ref.target, ref.epoch, ref.threadId, requestKey])
export const identityKey = (identity: IdentityContext) =>
  JSON.stringify([identity.principalId, identity.deviceId, identity.workspaceId, identity.generation])
export const currentScope = (scope: EnvironmentScope, versions: EnvironmentVersions) =>
  versions[scope.target]?.epoch === scope.epoch

// An unusable thread never authorizes a history read. The workspace can
// still select the authorized target in its filter.
export function notificationLink(target: unknown, thread: unknown): SessionLink | null {
  if (typeof target !== 'string' || !target || target.length > 128) return null
  const threadId = typeof thread === 'string' && thread.length > 0 && thread.length <= 128 ? thread : null
  return { target, threadId }
}

// Keep failures from retired reads and operations distinct. Each throw
// gets a fresh stack and carries no session, device or target information.
export const operationScopeChanged = () => new Error('连接或登录身份已变化。')
export const sessionChanged = () => new Error('会话已切换。')
export const sessionConnectionChanged = () => new Error('会话连接已变化。')
