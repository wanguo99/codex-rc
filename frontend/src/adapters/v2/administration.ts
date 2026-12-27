import { ApiError, isStubResponse, request, type ApiSchema } from '../../api'
import type { AdministrationPort, ManagedUser, Ticket } from '../../ports/administration'

const users = '/api/v2/admin/users'
const tickets = '/api/v2/admin/account-tickets'
const invites = '/api/v2/admin/open-invitations'
const userPath = (id: string) => users + '/' + encodeURIComponent(id)

function validate(ok: unknown): asserts ok {
  if (!ok) throw new Error('响应无效，请刷新核对。')
}

const validCode = (value: unknown) => typeof value === 'string' && /^[a-zA-Z0-9_-]{32,128}$/.test(value)
const text = (value: unknown) => typeof value === 'string' && !!value.trim()
function user(row: ApiSchema<'UserView'>): ManagedUser {
  const { id, username, enabled, platformRole, departed = false, mustChangePassword = false } = row ?? {}
  validate(
    text(id) &&
      text(username) &&
      typeof enabled === 'boolean' &&
      (platformRole === 'admin' || platformRole === 'user') &&
      typeof departed === 'boolean' &&
      typeof mustChangePassword === 'boolean',
  )
  return { id, username, enabled, platformRole, departed, mustChangePassword }
}

function ticket(row: ApiSchema<'TicketView'>): Ticket {
  const { id, username, purpose, expiresAt } = row ?? {}
  validate(
    text(id) &&
      (purpose === 'invite' || purpose === 'recovery') &&
      typeof username === 'string' &&
      (purpose === 'invite' || !!username) &&
      Number.isFinite(expiresAt),
  )
  return { id, username, purpose, expiresAt }
}

function items<T>(value: { items: T[] }) {
  validate(Array.isArray(value.items))
  return value.items
}

const canonical = (value: string) => value.trim().toLowerCase()
export const administrationPort: AdministrationPort = {
  async directory(includeTickets, signal) {
    // One deadline and one publication for all three reads. Placeholder lists
    // are unavailable even when their wire representation is an empty array.
    const records = items(await request<ApiSchema<'UserList'>>(users, undefined, 'GET', signal)).map(user)
    const result: Ticket[] = []
    const unavailable: string[] = []
    if (includeTickets) {
      const issued = await request<ApiSchema<'TicketList'>>(tickets, undefined, 'GET', signal)
      const open = await request<ApiSchema<'OpenInvitationList'>>(invites, undefined, 'GET', signal)
      if (isStubResponse(issued)) unavailable.push('定向邀请及恢复码')
      else
        for (const row of items(issued)) {
          validate(text(row?.username))
          result.push(ticket(row))
        }
      if (isStubResponse(open)) unavailable.push('开放邀请')
      else for (const row of items(open)) result.push(ticket({ ...row, username: '', purpose: 'invite' }))
    }
    return { users: records, tickets: result.sort((a, b) => a.expiresAt - b.expiresAt), unavailable }
  },
  async create(input, signal) {
    const result = user(
      await request<ApiSchema<'UserView'>>(
        users,
        input satisfies ApiSchema<'CreateUserBody'>,
        'POST',
        signal,
      ),
    )
    validate(result.username === canonical(input.username) && result.platformRole === input.platformRole)
  },
  async generate(input, signal) {
    const result = await request<ApiSchema<'GeneratedUser'>>(
      users + '/generated',
      input satisfies ApiSchema<'GeneratedUserBody'>,
      'POST',
      signal,
    )
    const created = user(result.user)
    validate(
      created.username === canonical(input.username) &&
        created.platformRole === input.platformRole &&
        text(result.initialPassword),
    )
    return result.initialPassword
  },
  async changeRole(id, platformRole, signal) {
    const result = user(
      await request<ApiSchema<'UserView'>>(
        userPath(id) + '/role',
        { platformRole } satisfies ApiSchema<'SetPlatformRoleBody'>,
        'PATCH',
        signal,
      ),
    )
    validate(result.id === id && result.platformRole === platformRole)
  },
  async setEnabled(id, enabled, signal) {
    const result = user(
      await request<ApiSchema<'UserView'>>(
        userPath(id),
        { enabled } satisfies ApiSchema<'SetUserBody'>,
        'PATCH',
        signal,
      ),
    )
    validate(result.id === id && result.enabled === enabled)
  },
  async offboard(id, signal) {
    const result = user(await request<ApiSchema<'UserView'>>(userPath(id) + '/offboard', {}, 'POST', signal))
    validate(result.id === id && result.departed && !result.enabled)
  },
  async temporaryPassword(id, password, signal) {
    const result = await request<ApiSchema<'AcceptedResponse'>>(
      userPath(id) + '/temporary-password',
      { password } satisfies ApiSchema<'TemporaryPassword'>,
      'POST',
      signal,
    )
    validate(result.accepted === true)
  },
  async issue(input, signal) {
    const invite = 'expiresInSeconds' in input
    if (invite && !input.username) {
      const result = await request<ApiSchema<'IssuedOpenInvitation'>>(
        invites,
        { expiresInSeconds: input.expiresInSeconds } satisfies ApiSchema<'OpenInvitationBody'>,
        'POST',
        signal,
      )
      validate(text(result.id) && Number.isFinite(result.expiresAt) && validCode(result.code))
      return { username: '', code: result.code, expiresAt: result.expiresAt }
    }
    const purpose = invite ? 'invite' : 'recovery'
    const result = await request<ApiSchema<'IssuedTicket'>>(
      tickets,
      { ...input, purpose } satisfies ApiSchema<'IssueTicketBody'>,
      'POST',
      signal,
    )
    const value = ticket(result)
    validate(
      value.username === canonical(input.username) && value.purpose === purpose && validCode(result.code),
    )
    return { username: value.username, code: result.code, expiresAt: value.expiresAt }
  },
  async revoke(id, signal) {
    const result = await request<ApiSchema<'AcceptedResponse'>>(
      tickets + '/' + encodeURIComponent(id),
      undefined,
      'DELETE',
      signal,
    )
    validate(result.accepted === true)
  },
  failure(error) {
    const status = error instanceof ApiError ? error.status : 0
    return {
      expired: status === 401,
      inaccessible: status === 403 || status === 404,
      message:
        isStubResponse(error) ||
        [405, 501].includes(status) ||
        (status === 404 && error instanceof Error && ['Not Found', '请求失败'].includes(error.message))
          ? '当前服务暂不支持此操作。'
          : error instanceof Error
            ? error.message
            : '连接暂不可用。',
    }
  },
}
