// These keys are confined to the authenticated workspace instance. The native
// IDs are preserved separately for the version-specific HTTP adapters.
export type DeploymentMode = 'local' | 'central'
export type EnvironmentRef = { target: string }
export type EnvironmentScope = EnvironmentRef & { epoch: string }
export type SessionRef = EnvironmentScope & { threadId: string }
export type SessionLink = EnvironmentRef & { threadId: string | null }
export type IdentityContext = {
  mode: DeploymentMode
  principalId: string
  deviceId: string
  workspaceId: string | null
  generation: number
}
export type OperationRef = EnvironmentRef & {
  operationId: string
  threadId: string | null
}
export type EnvironmentVersions = Record<
  string,
  { epoch: string; revision: number; preferencesRevision?: number; catalogRevision?: number }
>

export const scopeKey = (scope: EnvironmentScope) => JSON.stringify([scope.target, scope.epoch])
export const sessionKey = (target: string, epoch: string, thread: string) =>
  JSON.stringify([target, epoch, thread])
export const interactionKey = (ref: SessionRef, requestKey: string) =>
  JSON.stringify([ref.target, ref.epoch, ref.threadId, requestKey])
export const identityKey = (identity: IdentityContext) =>
  JSON.stringify([
    identity.mode,
    identity.principalId,
    identity.deviceId,
    identity.workspaceId,
    identity.generation,
  ])
export const currentScope = (scope: EnvironmentScope, versions: EnvironmentVersions) =>
  versions[scope.target]?.epoch === scope.epoch
