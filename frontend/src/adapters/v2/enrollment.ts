import { managementFailure } from './managementFailure'
import { sameOperationId } from '../../domain/operation'
import { isStubResponse, opaqueId, request, type ApiSchema } from '../../api'
import type { EnrollmentPort, Pending } from '../../ports/enrollment'

const registrations = '/api/v2/environment-requests'
const text = (value: unknown) => typeof value === 'string' && !!value.trim()

function check(value: unknown): asserts value {
  if (!value) throw new Error('响应无效，请刷新核对。')
}

// The server may compress an IPv6 address. Never resolve a hostname or
// coerce a missing value into an endpoint.
function sameAddress(actual: string, expected: string) {
  if (!text(actual)) return false
  if (actual === expected) return true
  if (![actual, expected].every((value) => value.includes(':') && /^[a-fA-F0-9:.]+$/.test(value)))
    return false
  try {
    return new URL(`https://[${actual}]`).hostname === new URL(`https://[${expected}]`).hostname
  } catch {
    return false
  }
}
function pending(row: ApiSchema<'EnvironmentRequestView'>): Pending {
  check(
    row &&
      text(row.id) &&
      text(row.address) &&
      text(row.linuxUser) &&
      text(row.label) &&
      text(row.socketPath) &&
      Number.isInteger(row.port),
  )
  const { id, label, address, linuxUser, port, socketPath } = row
  return { id, label, address, linuxUser, port, socketPath }
}

export const enrollmentPort: EnrollmentPort = {
  async directory(signal) {
    const [bindings, requests, policy] = await Promise.all([
      request<ApiSchema<'ApprovalList'>>('/api/v2/approved-bindings', undefined, 'GET', signal),
      request<ApiSchema<'EnvironmentRequestList'>>(registrations, undefined, 'GET', signal),
      request<ApiSchema<'EnrollmentPolicy'>>('/api/v2/enrollment-policy', undefined, 'GET', signal),
    ])
    check(
      Array.isArray(bindings.items) &&
        Array.isArray(requests.items) &&
        typeof policy.selfService === 'boolean',
    )
    for (const field of [
      policy.directOnly,
      policy.windowsAvailable,
      policy.firstUseAvailable,
      policy.canRememberPassword,
    ])
      check(field === undefined || typeof field === 'boolean')
    return {
      approvals: policy.directOnly
        ? []
        : bindings.items
            .filter((item) => item?.targetId === null)
            .map((item) => {
              const value = pending(item)
              check(text(item.hostFingerprint))
              return { ...value, hostFingerprint: item.hostFingerprint }
            }),
      pending: requests.items.map(pending),
      requestsUnavailable: isStubResponse(requests),
      selfService: policy.selfService,
      windowsAvailable: policy.windowsAvailable === true,
      firstUseAvailable: policy.firstUseAvailable === true,
      canRememberPassword: policy.canRememberPassword === true,
    }
  },
  async inspect({ address, port, linuxUser }, signal) {
    // Never forward form state (especially credential or Socket fields) to discovery.
    const {
      sshPlatform: platform,
      confirmationId,
      fingerprint,
    } = await request<ApiSchema<'SSHHostConfirmation'>>(
      '/api/v2/ssh-host-check',
      { address, port, linuxUser } satisfies ApiSchema<'SSHHostCheck'>,
      'POST',
      signal,
    )
    check(platform === 'linux' || platform === 'windows' || platform === 'unknown')
    if (confirmationId == null && fingerprint == null) {
      check(platform !== 'unknown')
      return { platform }
    }
    check(confirmationId && fingerprint && text(confirmationId) && text(fingerprint))
    return { platform, confirmationId, fingerprint }
  },
  async enroll(
    { label, address, port, platform, linuxUser, confirmationId, fingerprint, credential },
    signal,
  ) {
    const operationId = opaqueId()
    const base = { label, address, port, confirmationId, credential: { ...credential, operationId } }
    const windows = platform === 'windows'
    const body = windows
      ? ({ ...base, windowsUser: linuxUser } satisfies ApiSchema<'WindowsEnrollment'>)
      : ({ ...base, linuxUser } satisfies ApiSchema<'SelfEnrollment'>)
    const result = await request<ApiSchema<'ConnectionStatus'>>(
      windows ? '/api/v2/enroll-windows-ssh' : '/api/v2/enroll-ssh',
      body,
      'POST',
      signal,
    )
    check(text(result.targetId) && ['offline', 'online', 'connecting', 'failed'].includes(result.state))
    check(result.operationId == null || sameOperationId(result.operationId, operationId))
    const { binding } = result
    check(
      binding?.targetId === result.targetId &&
        text(binding.hostFingerprint) &&
        (!fingerprint || binding.hostFingerprint === fingerprint) &&
        sameAddress(binding.address, address) &&
        binding.port === port &&
        binding.linuxUser === linuxUser &&
        (binding.sshPlatform ?? 'linux') === platform,
    )
    return {
      ready: result.state === 'online' ? result.targetId : undefined,
      createFirst: result.catalogEmpty === true,
    }
  },
  async register(input, signal) {
    const result = await request<ApiSchema<'EnrollmentResult'>>(
      registrations,
      input satisfies ApiSchema<'EnvironmentBody'>,
      'POST',
      signal,
    )
    check(
      (text(result.approvalId) && result.requestId == null) ||
        (text(result.requestId) && result.approvalId == null),
    )
    return result.approvalId || null
  },
  async claim(approvalId, signal) {
    const result = await request<ApiSchema<'TargetView'>>(
      '/api/v2/targets',
      { approvalId } satisfies ApiSchema<'ClaimBody'>,
      'POST',
      signal,
    )
    check(text(result.id))
  },
  async cancel(id, signal) {
    const result = await request<ApiSchema<'AcceptedResponse'>>(
      registrations + '/' + encodeURIComponent(id),
      undefined,
      'DELETE',
      signal,
    )
    check(result.accepted === true)
  },
  failure: managementFailure,
}
