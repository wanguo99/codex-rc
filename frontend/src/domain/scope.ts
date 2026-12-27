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
export const interactionKey = (ref: SessionRef, requestKey: string) =>
  JSON.stringify([ref.target, ref.epoch, ref.threadId, requestKey])
export const identityKey = (identity: IdentityContext) =>
  JSON.stringify([identity.principalId, identity.deviceId, identity.workspaceId, identity.generation])
export const currentScope = (scope: EnvironmentScope, versions: EnvironmentVersions) =>
  versions[scope.target]?.epoch === scope.epoch
