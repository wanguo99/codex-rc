import { opaqueId } from '../../shared/browser/opaqueId'
import { request } from '../http/client'
import type { ApiSchema } from './schema'
import { sameOperationId } from '../../domain/operation'
import type {
  Candidate,
  ConnectionPort,
  ConnectionStatus,
  ManagedTarget,
  PublicKey,
} from '../../ports/connections'
import { managementFailure } from './managementFailure'
import { check, text } from './managementValue'

const targets = '/api/v2/targets'
const target = (id: string) => targets + '/' + encodeURIComponent(id)
const states = ['offline', 'connecting', 'online', 'failed']
const revision = (n: number) => Number.isSafeInteger(n) && n >= 1

function entry(row: ApiSchema<'TargetView'>): ManagedTarget {
  const { id, label, status, manageable, configRevision, connectionState, lastVerifiedAt } = row ?? {}
  check(
    text(id) &&
      text(label) &&
      (status === 'disabled' || status === 'unconfigured') &&
      (connectionState === undefined || states.includes(connectionState)) &&
      (configRevision === undefined || revision(configRevision)) &&
      (lastVerifiedAt == null || Number.isFinite(lastVerifiedAt)),
  )
  return {
    id,
    label,
    status,
    manageable: manageable === true && row.role === 'owner' && row.kind === 'ssh',
    configRevision,
    connectionState,
    lastVerifiedAt,
  }
}

function status(
  id: string,
  row: ApiSchema<'ConnectionStatus'>,
  allowMissingBinding = false,
): ConnectionStatus {
  const {
    targetId,
    binding,
    state,
    lastVerifiedAt,
    operationId,
    errorCode,
    connectionEpoch,
    progress,
    manuallyDisconnected,
    recoveryPolicy,
    recoveryRevision,
  } = row
  check(
    targetId === id &&
      states.includes(state) &&
      (lastVerifiedAt == null || Number.isFinite(lastVerifiedAt)) &&
      (operationId == null || text(operationId)) &&
      (errorCode == null || text(errorCode)) &&
      (connectionEpoch == null || text(connectionEpoch)) &&
      (progress == null || ['waiting', 'checking', 'starting'].includes(progress)) &&
      (manuallyDisconnected === undefined || typeof manuallyDisconnected === 'boolean') &&
      (recoveryPolicy === undefined ||
        (['legacy', 'enabled', 'disabled'].includes(recoveryPolicy) &&
          Number.isSafeInteger(recoveryRevision) &&
          recoveryRevision >= 0)),
  )
  // Older disconnect receipts can omit the endpoint. Never reuse a stale binding.
  let endpoint: ConnectionStatus['binding']
  if (binding) {
    const { address, linuxUser, port, sshPlatform, hostFingerprint } = binding
    check(
      (binding.targetId === undefined || binding.targetId === id) &&
        text(address) &&
        text(linuxUser) &&
        Number.isInteger(port) &&
        port >= 1 &&
        port <= 65535 &&
        (sshPlatform === undefined || sshPlatform === 'linux' || sshPlatform === 'windows') &&
        (hostFingerprint === undefined || text(hostFingerprint)),
    )
    endpoint = { address, linuxUser, port, sshPlatform, hostFingerprint }
  } else check(allowMissingBinding && state === 'offline')
  return {
    targetId,
    state,
    binding: endpoint,
    lastVerifiedAt,
    operationId,
    errorCode: errorCode ?? null,
    connectionEpoch,
    progress,
    manuallyDisconnected,
    recoveryPolicy,
    recoveryRevision,
  }
}

function key(row: ApiSchema<'CredentialView'>): PublicKey {
  const { publicKey, kind, hasPrivateKey } = row ?? {}
  check(
    text(publicKey) &&
      revision(row.revision) &&
      (kind === 'dedicated' || kind === 'public_only') &&
      hasPrivateKey === (kind === 'dedicated'),
  )
  return { revision: row.revision, publicKey, hasPrivateKey }
}

function candidate(row: ApiSchema<'CandidateView'>): Candidate {
  check(text(row?.id) && row.revision >= 2 && row.hasPrivateKey)
  return { ...key(row), id: row.id }
}

async function remove(path: string, signal: AbortSignal) {
  const receipt = await request<ApiSchema<'AcceptedResponse'>>(path, undefined, 'DELETE', signal)
  check(receipt.accepted === true)
}

type Connect = ApiSchema<
  'PasswordConnect' | 'PrivateKeyConnect' | 'DedicatedConnect' | 'SavedPasswordConnect' | 'CandidateConnect'
>
export const connectionPort: ConnectionPort = {
  async list(signal) {
    const { items } = await request<ApiSchema<'TargetList'>>(targets, undefined, 'GET', signal)
    const records = items.map(entry)
    check(new Set(records.map((item) => item.id)).size === records.length)
    return records
  },
  async status(id, signal) {
    return status(
      id,
      await request<ApiSchema<'ConnectionStatus'>>(target(id) + '/status', undefined, 'GET', signal),
    )
  },
  async credentials(id, signal) {
    const row = await request<ApiSchema<'CredentialState'>>(
      target(id) + '/credentials',
      undefined,
      'GET',
      signal,
    )
    const saved = row.savedPassword
    check(
      (row.canRememberPassword === undefined || typeof row.canRememberPassword === 'boolean') &&
        (saved == null || text(saved.revision)),
    )
    const active = row.active === null ? null : key(row.active)
    const next = row.candidate === null ? null : candidate(row.candidate)
    check(!next || (active && next.revision > active.revision))
    return {
      active,
      candidate: next,
      savedPassword: saved ? { revision: saved.revision } : null,
      canRememberPassword: row.canRememberPassword === true,
    }
  },
  async generate(id, publicKey, signal) {
    // An empty object uses the service's existing dedicated-key default.
    const body =
      publicKey === null
        ? {}
        : ({ method: 'public_only', publicKey } satisfies ApiSchema<'RegisterPublicKey'>)
    const created = key(
      await request<ApiSchema<'CredentialView'>>(target(id) + '/credentials', body, 'POST', signal),
    )
    check(created.hasPrivateKey === (publicKey === null))
    return created
  },
  async prepare(id, expectedRevision, signal) {
    const created = candidate(
      await request<ApiSchema<'CandidateView'>>(
        target(id) + '/credentials/rotate',
        { expectedRevision } satisfies ApiSchema<'RotateBody'>,
        'POST',
        signal,
      ),
    )
    check(created.revision > expectedRevision)
    return created
  },
  discard: (id, candidate, signal) =>
    remove(target(id) + '/credentials/candidates/' + encodeURIComponent(candidate), signal),
  forget: (id, revision, signal) =>
    remove(target(id) + '/saved-password?revision=' + encodeURIComponent(revision), signal),
  async connect(id, input, signal) {
    const operationId = opaqueId()
    const body = { ...input, operationId } satisfies Connect
    const reply = status(
      id,
      await request<ApiSchema<'ConnectionStatus'>>(target(id) + '/connect', body, 'POST', signal),
    )
    check(reply.operationId != null && sameOperationId(reply.operationId, operationId))
    return reply
  },
  async reconnect(id, signal) {
    const body = { operationId: opaqueId() } satisfies ApiSchema<'ReconnectBody'>
    // The server may return an already active connection with its original operation ID.
    return status(
      id,
      await request<ApiSchema<'ConnectionStatus'>>(target(id) + '/reconnect', body, 'POST', signal),
    )
  },
  async disconnect(id, connectionEpoch, signal) {
    const body = { connectionEpoch } satisfies ApiSchema<'DisconnectBody'>
    return status(
      id,
      await request<ApiSchema<'ConnectionStatus'>>(target(id) + '/disconnect', body, 'POST', signal),
      true,
    )
  },
  async recovery(id, policy, expectedRevision, connectionEpoch, signal) {
    const body = { policy, expectedRevision, connectionEpoch } satisfies ApiSchema<'RecoveryBody'>
    const reply = status(
      id,
      await request<ApiSchema<'ConnectionStatus'>>(target(id) + '/recovery', body, 'POST', signal),
    )
    check(reply.recoveryPolicy === policy && reply.recoveryRevision === expectedRevision + 1)
    return reply
  },
  async rename(id, label, expectedRevision, signal) {
    const body = { label, expectedRevision } satisfies ApiSchema<'RenameTarget'>
    const result = entry(await request<ApiSchema<'TargetView'>>(target(id), body, 'PATCH', signal))
    check(result.id === id && result.configRevision === expectedRevision + 1)
  },
  remove: (id, signal) => remove(target(id), signal),
  failure: managementFailure,
}
