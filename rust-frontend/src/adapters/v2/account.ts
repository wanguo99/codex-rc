import { ApiError } from '../../shared/requestFailure'
import { isStubResponse } from '../http/reply'
import { request } from '../http/client'
import type { ApiSchema } from './schema'
import type { AccountPort, RecoverySettings } from '../../ports/account'

const recovery = '/api/v2/auth/recovery-settings'

function check(valid: boolean) {
  if (!valid) throw new Error('响应无效，请刷新核对。')
}

function readSettings({ method, question }: ApiSchema<'RecoverySettings'>): RecoverySettings {
  check(
    method === null || method === 'code'
      ? question == null
      : (method === 'question' || method === 'both') &&
          (question === 'imaginary-place' ||
            question === 'imaginary-character' ||
            question === 'personal-phrase'),
  )
  return { method: method ?? null, question: question ?? null }
}

function recoveryCode({ code }: ApiSchema<'RecoveryConfigured'>) {
  check(typeof code === 'string' && !!code.trim())
  return code!
}

export const accountPort: AccountPort = {
  async changePassword(input, signal) {
    // HTTP also validates the authenticated session reply.
    await request('/api/v2/auth/password', input satisfies ApiSchema<'PasswordChangeBody'>, 'POST', signal)
  },
  async register(input, signal) {
    const result = await request<ApiSchema<'RecoveryConfigured'>>(
      '/api/v2/auth/register',
      input satisfies ApiSchema<'RegisterAccount'>,
      'POST',
      signal,
    )
    check(readSettings(result).method === 'code')
    return recoveryCode(result)
  },
  async recover(input, signal) {
    const result = await request<ApiSchema<'AcceptedResponse'>>(
      '/api/v2/auth/recover',
      input satisfies ApiSchema<'SelfRecovery'>,
      'POST',
      signal,
    )
    check(result.accepted === true)
  },
  async consume(input, signal) {
    const result = await request<ApiSchema<'AcceptedResponse'>>(
      '/api/v2/auth/account-tickets/consume',
      input satisfies ApiSchema<'ConsumeTicket'>,
      'POST',
      signal,
    )
    check(result.accepted === true)
  },
  async recoverySettings(signal) {
    return readSettings(await request<ApiSchema<'RecoverySettings'>>(recovery, undefined, 'GET', signal))
  },
  async saveRecovery(input, signal) {
    const result = await request<ApiSchema<'RecoveryConfigured'>>(
      recovery,
      input satisfies ApiSchema<'ConfigureRecovery'>,
      'POST',
      signal,
    )
    const { method, question } = readSettings(result)
    check(method === input.method && question === (input.method === 'code' ? null : input.question))
    if (method === 'question') check(result.code == null)
    return { method: input.method, code: method === 'question' ? '' : recoveryCode(result) }
  },
  failure(error) {
    const status = error instanceof ApiError ? error.status : 0
    return {
      message:
        isStubResponse(error) || [404, 405, 501].includes(status)
          ? '当前服务暂不支持此操作。'
          : error instanceof Error
            ? error.message
            : '请求失败，请核对结果。',
      expired: status === 401,
      rejected:
        error instanceof ApiError &&
        !error.stub &&
        error.phase !== 'unverified' &&
        [403, 409, 422, 429].includes(status),
    }
  },
}
