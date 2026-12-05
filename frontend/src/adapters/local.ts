import { ApiError, request, setOperationScope, outstandingOperations, releaseOperation } from '../api'
import {
  normalizeState,
  normalizeThread,
  normalizeHistoryPage,
  normalizeActivityPage,
  normalizeItemContent,
  normalizePendingRequests,
} from '../types'
import type { components } from '../generated-api'
import { parseVersions, subscribeEvents } from './events'
import type {
  InteractionSnapshot,
  WorkspaceAdapter,
  AuthState,
  LoginInput,
  PendingSummary,
  WorkspaceEvent,
} from './ports'
import type { CatalogQuery, CatalogPage } from '../domain/environment'
import type { EnvironmentScope, SessionRef, IdentityContext } from '../domain/scope'
import { emptyOrganization, type Organization, type PreferenceSnapshot } from '../domain/preferences'
import { normalizeTagPreferences } from '../sessionTags'
import {
  parseOperationState,
  type CommandControl,
  type CommandRecord,
  type SessionCommand,
  type OperationHistoryQuery,
} from '../domain/operation'
import { queueRequest, type QueueSnapshot } from '../domain/queue'
import type { HistoryPage, Answer } from '../domain/session'
import { lifecycleSubject, type LifecycleCommand, type LifecycleSubject } from '../domain/lifecycle'
import { MAX_BATCH } from '../sessionSelection'

type Schema<T extends keyof components['schemas']> = components['schemas'][T]
const get = <T>(path: string, signal: AbortSignal) => request<T>('/api/v1' + path, undefined, 'GET', signal)
const check = (scope: EnvironmentScope) => {
  if (scope.target !== 'local' || !scope.epoch) throw new Error('本地运行环境已变化。')
}
const accountRoles: Record<string, string> = {
  owner: '所有者',
  read: '只读设备',
  message: '消息操作设备',
  interactive: '交互操作设备',
}
const lifecyclePath = (threadId: string | null) =>
  '/api/v1/threads' + (threadId === null ? '' : '/' + encodeURIComponent(threadId))
function operationThread(path: string) {
  if (path === lifecyclePath(null)) return null
  const match = /^\/api\/v1\/threads\/([^/]+)(?:\/|$)/.exec(path)
  if (!match) return undefined
  try {
    return decodeURIComponent(match[1])
  } catch {
    return undefined
  }
}
function localLifecycleOperations(subject: LifecycleSubject) {
  if (subject.target !== 'local') throw new Error('本地运行环境已变化。')
  const base = lifecyclePath(subject.threadId)
  const paths =
    subject.threadId === null ? [base] : [base, base + '/resume', base + '/archive', base + '/unarchive']
  return outstandingOperations().filter((item) => paths.includes(item.path))
}
export async function readLocalInteractions(ref: SessionRef, signal: AbortSignal) {
  check(ref)
  const result = await get<Schema<'InteractionsResponse'>>(
    '/threads/' + encodeURIComponent(ref.threadId) + '/interactions',
    signal,
  )
  return { needsAttention: result.needsAttention, pending: normalizePendingRequests(result.pending) }
}
export class LocalAdapter implements WorkspaceAdapter {
  readonly environmentLabels = false
  readonly archivedHistorySearch = false
  readonly lifecycleBatchLimit = MAX_BATCH
  readonly passwordEndpoint = '/api/v1/auth/password'
  readonly promptEndpoint = '/api/v1/prompts' as const
  private generation = 0
  private method: AuthState['method'] = 'token'
  async identity(signal: AbortSignal): Promise<AuthState> {
    const generation = this.generation
    const value = await get<Schema<'SessionResponse'>>('/auth/session', signal)
    signal.throwIfAborted()
    if (generation !== this.generation) throw new Error('登录会话已变化。')
    this.method = value.authMode ?? 'token'
    const identity =
      value.authenticated && value.deviceId && value.permissions?.includes('read')
        ? {
            mode: 'local' as const,
            principalId: value.linuxUid != null ? 'uid:' + value.linuxUid : 'device:' + value.deviceId,
            deviceId: value.deviceId,
            workspaceId: null,
            generation,
          }
        : null
    setOperationScope(value.deviceId ?? undefined)
    return {
      authenticated: value.authenticated,
      deviceId: value.deviceId ?? undefined,
      method: this.method,
      mustChangePassword: !!value.mustChangePassword,
      promptLibraryAccess: value.role === 'owner' && !!identity,
      manageThreads: !!identity && !value.mustChangePassword && !!value.permissions?.includes('manage'),
      deleteThreads: !!identity && !value.mustChangePassword && !!value.permissions?.includes('delete'),
      identity,
      account: identity
        ? {
            name: value.username || value.linuxUser || (this.method === 'token' ? '受信设备' : '当前账户'),
            roleLabel: accountRoles[value.role ?? ''] ?? '已认证用户',
            canDevices: !!value.permissions?.includes('devices'),
          }
        : undefined,
    }
  }
  async login(input: LoginInput) {
    this.generation++
    if (this.method === 'ssh') await request('/api/v1/auth/ssh', {})
    else
      await request('/api/v1/auth/login', {
        ...(this.method === 'password' ? { username: input.username } : {}),
        password: input.password,
        remember: input.remember,
      })
  }
  clearIdentity() {
    this.generation++
    setOperationScope()
  }
  async pair(code: string, remember: boolean) {
    if (this.method !== 'token') throw new Error('当前服务不支持设备配对。')
    this.generation++
    await request('/api/v1/auth/pair', { code, remember })
  }
  async state(signal: AbortSignal) {
    return normalizeState(await get<Schema<'StateResponse'>>('/state', signal))
  }
  async listEnvironments(signal: AbortSignal) {
    const state = await this.state(signal)
    return [
      {
        target: 'local',
        label: '本机',
        manageable: true,
        creationRestricted: state.restricted,
        connection: state.connected ? ('online' as const) : ('offline' as const),
      },
    ]
  }
  async scanCatalog(scope: EnvironmentScope) {
    check(scope)
    await request<Schema<'ScanResponse'>>('/api/v1/threads/scan', {})
  }
  async readLifecyclePermissions(scope: EnvironmentScope, signal: AbortSignal) {
    check(scope)
    const [auth, state] = await Promise.all([
      get<Schema<'SessionResponse'>>('/auth/session', signal),
      this.state(signal),
    ])
    if (!state.connected || state.epoch !== scope.epoch) throw new Error('会话连接已变化。')
    const permissions = auth.authenticated && !auth.mustChangePassword ? (auth.permissions ?? []) : []
    const manage = permissions.includes('manage')
    return { manage, delete: permissions.includes('delete'), create: manage && !state.restricted }
  }
  async readResumeSocket(scope: EnvironmentScope, signal: AbortSignal) {
    check(scope)
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== scope.epoch) throw new Error('会话连接已变化。')
    return ''
  }
  async searchHistory(
    ref: SessionRef,
    query: { text: string; cursor: string | null; archived: boolean },
    signal: AbortSignal,
  ) {
    check(ref)
    if (query.archived) throw new Error('本地归档会话暂不支持历史搜索。')
    const result = await request<Schema<'HistorySearchPage'>>(
      lifecyclePath(ref.threadId) + '/history-search',
      { query: query.text, cursor: query.cursor },
      'POST',
      signal,
    )
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== ref.epoch) throw new Error('会话连接已变化。')
    return result
  }
  async readSessionDetails(ref: SessionRef, signal: AbortSignal) {
    check(ref)
    const path = '/threads/' + encodeURIComponent(ref.threadId)
    const [children, goal] = await Promise.allSettled([
      get<Schema<'ChildrenResponse'>>(path + '/children', signal),
      get<Schema<'GoalResponse'>>(path + '/goal', signal),
    ])
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== ref.epoch) throw new Error('会话连接已变化。')
    return {
      children: children.status === 'fulfilled' ? children.value.items : [],
      goal: goal.status === 'fulfilled' ? goal.value.goal : null,
      unavailable: children.status === 'rejected' || goal.status === 'rejected',
    }
  }
  async readDirectories(scope: EnvironmentScope, cursor: string | null, signal: AbortSignal) {
    check(scope)
    if (cursor !== null) throw new Error('本地工作目录没有分页。')
    const page = await get<Schema<'WorkspaceCatalog'>>('/workspaces', signal)
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== scope.epoch) throw new Error('会话连接已变化。')
    return {
      ...scope,
      items: page.items.map(({ id, cwd }) => ({ id, cwd })),
      nextCursor: null,
      complete: page.complete,
    }
  }
  async readLifecycleOperations(subject: LifecycleSubject, signal: AbortSignal) {
    return Promise.all(
      localLifecycleOperations(subject).map(async ({ id }) => {
        try {
          return await this.readLifecycleOperation(subject, id, signal)
        } catch (error) {
          signal.throwIfAborted()
          if (error instanceof ApiError && [401, 403].includes(error.status)) throw error
          return { id, state: 'unknown' as const }
        }
      }),
    )
  }
  async readLifecycleOperation(subject: LifecycleSubject, id: string, signal: AbortSignal) {
    const entry = localLifecycleOperations(subject).find((item) => item.id === id)
    if (!entry) throw new Error('该设备没有对应的待核对操作。')
    const result = await get<Schema<'OperationStatus'>>('/operations/' + encodeURIComponent(id), signal)
    if (
      result.operationId !== id ||
      (subject.threadId !== null && result.resourceId && result.resourceId !== subject.threadId)
    )
      throw new Error('操作记录范围不匹配。')
    const state = parseOperationState(result.state)
    if (state === 'confirmed' || state === 'rejected') releaseOperation(entry.path, id)
    return { id, state, resourceId: result.resourceId ?? undefined }
  }
  async readOperationHistory(target: string, query: OperationHistoryQuery, signal: AbortSignal) {
    if (target !== 'local' || query.cursor) throw new Error('本地操作记录范围无效。')
    const items = await Promise.all(
      outstandingOperations().flatMap(({ id, path }) => {
        const threadId = operationThread(path)
        if (threadId === undefined || (query.threadId && threadId !== query.threadId)) return []
        return [
          this.readOperationForDevice(id, signal)
            .then((record) => ({ ...record, target, threadId }))
            .catch((error) => {
              signal.throwIfAborted()
              if (error instanceof ApiError && [401, 403].includes(error.status)) throw error
              return { id, target, threadId, state: 'unknown' as const }
            }),
        ]
      }),
    )
    return { items: items.filter((item) => !query.state || item.state === query.state), nextCursor: null }
  }
  async reviewOperation(subject: LifecycleSubject, id: string, signal: AbortSignal): Promise<CommandRecord> {
    const entry = outstandingOperations().find(
      (item) => item.id === id && operationThread(item.path) === subject.threadId,
    )
    if (subject.target !== 'local' || !entry) throw new Error('该设备没有对应的待核对操作。')
    return this.reviewOperationForDevice(entry.path, id, signal)
  }
  async submitLifecycle(command: LifecycleCommand, onId: (id: string) => void) {
    const { scope, kind } = command
    check(scope)
    const subject = lifecycleSubject(command)
    if (localLifecycleOperations(subject).length) throw new Error('请先核对原操作。')
    let path = lifecyclePath(subject.threadId)
    if (kind !== 'create' && kind !== 'rename' && kind !== 'delete') path += '/' + kind
    const fields =
      kind === 'create'
        ? { workspaceId: command.directoryId }
        : kind === 'rename'
          ? { name: command.name.trim(), archived: command.archived }
          : kind === 'delete'
            ? { confirmId: command.confirmId, archived: command.archived }
            : kind === 'unarchive'
              ? { archived: true }
              : {}
    const result = await request<Schema<'OperationResponse'>>(
      path,
      { ...fields, connectionEpoch: scope.epoch },
      kind === 'delete' ? 'DELETE' : kind === 'rename' ? 'PATCH' : 'POST',
      undefined,
      onId,
    )
    if (
      result.state === 'confirmed' &&
      ((kind === 'create' && !result.resourceId) ||
        (kind === 'resume' && result.resourceId !== scope.threadId))
    )
      throw new Error('操作结果范围不匹配。')
    return {
      id: result.operationId,
      state: parseOperationState(result.state),
      resourceId: result.resourceId ?? undefined,
    }
  }
  async loadCatalog(query: CatalogQuery, signal: AbortSignal) {
    const state = await this.state(signal)
    if (!state.connected || !state.epoch) return [{ target: 'local', kind: 'unavailable' as const }]
    const params = new URLSearchParams({
      kind: query.archived ? 'archived' : 'catalog',
      search: query.search,
    })
    const page = await get<Schema<'SavedPage'>>('/threads?' + params, signal)
    const current = await this.state(signal)
    if (current.epoch !== state.epoch || !current.connected)
      return [{ target: 'local', kind: 'unavailable' as const }]
    const active = query.archived
      ? []
      : current.threads.filter(
          (t) => !query.search || (t.title + ' ' + t.id).toLowerCase().includes(query.search.toLowerCase()),
        )
    return [
      {
        kind: 'ready' as const,
        page: {
          target: 'local',
          epoch: state.epoch,
          rows: [
            ...new Map(
              [...page.threads.map(normalizeThread), ...active].map((row) => [row.id, row]),
            ).values(),
          ],
          nextCursor: page.nextCursor ?? null,
          loadedIds: current.threads.map((t) => t.id),
          loadedComplete: true,
        },
      },
    ]
  }
  async readPreferences(scope: EnvironmentScope, signal: AbortSignal): Promise<PreferenceSnapshot> {
    check(scope)
    let value: Schema<'PreferencesResponse'> | null
    try {
      value = await get<Schema<'PreferencesResponse'>>('/preferences', signal)
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 409)) throw e
      value = null
    }
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== scope.epoch) throw new Error('会话连接已变化。')
    return value
      ? {
          target: scope.target,
          epoch: scope.epoch,
          scope: value.scope,
          revision: value.revision,
          writable: value.writable !== false,
          temporary: false,
          data: {
            pins: value.data.pins ?? [],
            manualOrder: value.data.manualOrder ?? [],
            seen: value.data.seen ?? {},
            ...normalizeTagPreferences(value.data),
          },
        }
      : { ...scope, scope: null, revision: 0, writable: false, temporary: true, data: emptyOrganization() }
  }
  async writePreferences(current: PreferenceSnapshot, data: Organization): Promise<PreferenceSnapshot> {
    check(current)
    if (!current.writable || !current.scope) throw new Error('偏好暂不可写入。')
    await request<Schema<'PreferencesResponse'>>(
      '/api/v1/preferences',
      {
        revision: current.revision,
        scope: current.scope,
        connectionEpoch: current.epoch,
        data,
      },
      'PATCH',
    )
    // Even a successful write is read back from the still-current account.
    return this.readPreferences(current, AbortSignal.timeout(12000))
  }
  async readCatalogPage(
    scope: EnvironmentScope,
    query: CatalogQuery,
    cursor: string | null,
    signal: AbortSignal,
  ): Promise<CatalogPage> {
    check(scope)
    const params = new URLSearchParams({
      kind: query.archived ? 'archived' : 'catalog',
      search: query.search,
      ...(cursor === null ? {} : { cursor }),
    })
    const page = await get<Schema<'SavedPage'>>('/threads?' + params, signal)
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== scope.epoch) throw new Error('会话连接已变化。')
    return {
      ...scope,
      rows: page.threads.map(normalizeThread),
      nextCursor: page.nextCursor ?? null,
      loadedIds: state.threads.map((t) => t.id),
      loadedComplete: true,
    }
  }
  async readTranscript(
    ref: SessionRef,
    query: { archived: boolean; cursor?: string },
    signal: AbortSignal,
  ): Promise<HistoryPage> {
    check(ref)
    const path = '/threads/' + encodeURIComponent(ref.threadId)
    const params = new URLSearchParams({
      view: 'messages',
      limit: '30',
      archived: String(query.archived),
      ...(query.cursor ? { cursor: query.cursor } : {}),
    })
    const page = await get<Schema<'TranscriptPage'>>(path + '/transcript?' + params, signal)
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== ref.epoch) throw new Error('会话连接已变化。')
    return normalizeHistoryPage(page)
  }
  async readActivity(
    ref: SessionRef,
    turnId: string,
    query: { archived: boolean; cursor?: string },
    signal: AbortSignal,
  ) {
    check(ref)
    const path = '/threads/' + encodeURIComponent(ref.threadId)
    const params = new URLSearchParams({
      limit: '30',
      archived: String(query.archived),
      ...(query.cursor ? { cursor: query.cursor } : {}),
    })
    const page = await get<Schema<'ActivityPage'>>(
      path + '/turns/' + encodeURIComponent(turnId) + '/activity?' + params,
      signal,
    )
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== ref.epoch) throw new Error('会话连接已变化。')
    return normalizeActivityPage(page)
  }
  async readItemContent(
    ref: SessionRef,
    turnId: string,
    itemId: string,
    query: { archived: boolean; field: 'text' | 'output'; offset: number },
    signal: AbortSignal,
  ) {
    check(ref)
    const path = '/threads/' + encodeURIComponent(ref.threadId)
    const params = new URLSearchParams({
      turnId,
      archived: String(query.archived),
      field: query.field,
      offset: String(query.offset),
    })
    const page = await get<Schema<'ItemContentResponse'>>(
      path + '/items/' + encodeURIComponent(itemId) + '?' + params,
      signal,
    )
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== ref.epoch) throw new Error('会话连接已变化。')
    return normalizeItemContent(page)
  }
  async readInteractions(ref: SessionRef, signal: AbortSignal): Promise<InteractionSnapshot> {
    check(ref)
    const result = await readLocalInteractions(ref, signal)
    const control = await this.readCommandControl(ref, signal)
    return {
      attached: control.thread.attached,
      pendingUncertain: !!control.thread.pendingUncertain,
      needsAttention: result.needsAttention,
      permitted: control.approvalPermitted,
      messagePermitted: control.permitted,
      pending: result.pending,
      operations: control.operations,
    }
  }
  async submitInteraction(
    ref: SessionRef,
    key: string,
    answer: Answer,
    onId: (id: string) => void,
  ): Promise<CommandRecord> {
    check(ref)
    const path =
      '/api/v1/threads/' +
      encodeURIComponent(ref.threadId) +
      '/interactions/' +
      encodeURIComponent(key) +
      '/responses'
    if (outstandingOperations().some((item) => item.path === path)) throw new Error('请先核对原操作。')
    const result = await request<Schema<'OperationResponse'>>(
      path,
      { ...answer, connectionEpoch: ref.epoch },
      'POST',
      undefined,
      onId,
    )
    return { id: result.operationId, state: parseOperationState(result.state) }
  }
  async readQueue(ref: SessionRef, signal: AbortSignal): Promise<QueueSnapshot> {
    check(ref)
    const page = await get<Schema<'QueueResponse'>>(
      '/threads/' + encodeURIComponent(ref.threadId) + '/queue',
      signal,
    )
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== ref.epoch) throw new Error('会话连接已变化。')
    return { available: page.available, items: page.items, snapshot: page.snapshot ?? null }
  }
  async readCommandControl(ref: SessionRef, signal: AbortSignal): Promise<CommandControl> {
    check(ref)
    const auth = await get<Schema<'SessionResponse'>>('/auth/session', signal)
    const state = await this.state(signal)
    const thread = state.threads.find((item) => item.id === ref.threadId)
    if (!state.connected || state.epoch !== ref.epoch || !thread) throw new Error('会话连接已变化。')
    const base = '/api/v1/threads/' + encodeURIComponent(ref.threadId)
    const operations = await Promise.all(
      outstandingOperations()
        .filter(
          (item) =>
            item.path === base + '/settings' ||
            item.path === base + '/messages' ||
            item.path === base + '/interrupt' ||
            item.path === base + '/queue' ||
            item.path.startsWith(base + '/queue/') ||
            item.path.startsWith(base + '/interactions/'),
        )
        .map(async (item) => {
          try {
            const result = await this.readCommand(ref, item.id, signal)
            if (result.state === 'confirmed' || result.state === 'rejected')
              releaseOperation(item.path, item.id)
            return result
          } catch {
            return { id: item.id, state: 'unknown' as const }
          }
        }),
    )
    return {
      thread,
      permitted: auth.authenticated && !auth.mustChangePassword && !!auth.permissions?.includes('message'),
      settingsPermitted:
        auth.authenticated && !auth.mustChangePassword && !!auth.permissions?.includes('model'),
      approvalPermitted:
        auth.authenticated && !auth.mustChangePassword && !!auth.permissions?.includes('approve'),
      operations,
    }
  }
  private async reviewOperationForDevice(
    path: string,
    id: string,
    signal: AbortSignal,
  ): Promise<CommandRecord> {
    let result: CommandRecord
    try {
      result = await this.readOperationForDevice(id, signal)
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 404)) throw e
      result = { id, state: 'unknown' }
    }
    if (signal.aborted) throw new Error('操作核对已取消。')
    if (result.state === 'confirmed' || result.state === 'rejected' || result.state === 'unknown') {
      releaseOperation(path, id)
      return { ...result, reviewed: result.state === 'unknown' }
    }
    throw new Error('操作仍在提交或等待确认，请稍后核对。')
  }
  async readCommand(ref: SessionRef, id: string, signal: AbortSignal): Promise<CommandRecord> {
    check(ref)
    return this.readOperationForDevice(id, signal)
  }
  private async readOperationForDevice(id: string, signal: AbortSignal) {
    const value = await get<Schema<'OperationStatus'>>('/operations/' + encodeURIComponent(id), signal)
    if (value.operationId !== id) throw new Error('操作记录不匹配。')
    return { id, state: parseOperationState(value.state), updatedAt: value.updatedAt }
  }
  async submitCommand(
    ref: SessionRef,
    command: SessionCommand,
    onId: (id: string) => void,
  ): Promise<CommandRecord> {
    check(ref)
    const base = '/api/v1/threads/' + encodeURIComponent(ref.threadId)
    const wire =
      command.kind === 'message' || command.kind === 'interrupt'
        ? {
            path: base + (command.kind === 'message' ? '/messages' : '/interrupt'),
            method: 'POST',
            body: Object.fromEntries(Object.entries(command).filter(([key]) => key !== 'kind')),
          }
        : command.kind === 'settings' || command.kind === 'permissions'
          ? {
              path: base + '/settings',
              method: 'PATCH',
              body: Object.fromEntries(Object.entries(command).filter(([key]) => key !== 'kind')),
            }
          : queueRequest(base + '/queue', command)
    if (outstandingOperations().some((item) => item.path === wire.path)) throw new Error('请先核对原操作。')
    const result = await request<Schema<'OperationResponse'>>(
      wire.path,
      { ...wire.body, connectionEpoch: ref.epoch },
      wire.method,
      undefined,
      onId,
    )
    return { id: result.operationId, state: parseOperationState(result.state) }
  }
  async readModels(ref: SessionRef, signal: AbortSignal) {
    check(ref)
    const result = await get<Schema<'ModelsResponse'>>(
      '/threads/' + encodeURIComponent(ref.threadId) + '/models',
      signal,
    )
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== ref.epoch) throw new Error('会话连接已变化。')
    return result
  }
  async readProfiles(ref: SessionRef, signal: AbortSignal) {
    check(ref)
    const result = await get<Schema<'PermissionProfilesResponse'>>(
      '/threads/' + encodeURIComponent(ref.threadId) + '/permission-profiles',
      signal,
    )
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== ref.epoch) throw new Error('会话连接已变化。')
    return result
  }
  async readLimits(scope: EnvironmentScope, signal: AbortSignal) {
    check(scope)
    const result = await get<Schema<'LimitsResponse'>>('/account/limits', signal)
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== scope.epoch) throw new Error('运行环境已变化。')
    return result
  }
  async readPendingIndex(scope: EnvironmentScope, signal: AbortSignal) {
    check(scope)
    const state = await this.state(signal)
    if (!state.connected || state.epoch !== scope.epoch) throw new Error('会话连接已变化。')
    const items: PendingSummary[] = state.threads
      .filter((row) => row.needsAttention || row.pendingCount || row.pendingUncertain)
      .map((row) => ({
        threadId: row.id,
        title: row.title,
        pendingKeys: row.pendingKeys ?? [],
        pendingCount: row.pendingCount,
        pendingUncertain: !!row.pendingUncertain,
        attached: row.attached,
        blockingAttention: row.blockingAttention ?? null,
      }))
    return { ...scope, revision: state.revision, complete: true, items }
  }
  subscribe(_identity: IdentityContext, listener: (event: WorkspaceEvent) => void) {
    return subscribeEvents(
      '/api/v1/events',
      [],
      (value) => {
        if (!value || typeof value !== 'object') return null
        const event = value as Record<string, unknown>
        if (event.schemaVersion !== 1 || !['state.snapshot', 'state.delta'].includes(String(event.type)))
          return null
        const data = event.data as Record<string, unknown> | undefined
        return parseVersions({
          local: {
            epoch: event.epoch,
            revision: event.revision,
            preferencesRevision: data?.preferencesRevision,
            catalogRevision: data?.catalogRevision,
          },
        })
      },
      listener,
    )
  }
}
