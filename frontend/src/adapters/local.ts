import { ApiError, request, setOperationScope } from '../api'
import {
  normalizeState,
  normalizeThread,
  normalizeHistoryPage,
  normalizeActivityPage,
  normalizeItemContent,
} from '../types'
import type { components } from '../generated-api'
import { parseVersions, subscribeEvents } from './events'
import type { WorkspaceReader, AuthState, LoginInput, PendingSummary, WorkspaceEvent } from './ports'
import type { CatalogQuery, CatalogPage } from '../domain/environment'
import type { EnvironmentScope, SessionRef, IdentityContext } from '../domain/scope'
import { emptyOrganization, type Organization, type PreferenceSnapshot } from '../domain/preferences'
import { normalizeTagPreferences } from '../sessionTags'
import type { HistoryPage } from '../domain/session'

type Schema<T extends keyof components['schemas']> = components['schemas'][T]
const get = <T>(path: string, signal: AbortSignal) => request<T>('/api/v1' + path, undefined, 'GET', signal)
const check = (scope: EnvironmentScope) => {
  if (scope.target !== 'local' || !scope.epoch) throw new Error('本地运行环境已变化。')
}
export class LocalAdapter implements WorkspaceReader {
  readonly environmentLabels = false
  readonly passwordEndpoint = '/api/v1/auth/password'
  readonly promptEndpoint = '/api/v1/prompts' as const
  private generation = 0
  private method: AuthState['method'] = 'token'
  async identity(signal: AbortSignal): Promise<AuthState> {
    const value = await get<Schema<'SessionResponse'>>('/auth/session', signal)
    this.method = value.authMode ?? 'token'
    const identity =
      value.authenticated && value.deviceId && value.permissions?.includes('read')
        ? {
            mode: 'local' as const,
            principalId: value.linuxUid != null ? 'uid:' + value.linuxUid : 'device:' + value.deviceId,
            deviceId: value.deviceId,
            workspaceId: null,
            generation: this.generation,
          }
        : null
    setOperationScope(value.deviceId ?? undefined)
    return {
      authenticated: value.authenticated,
      method: this.method,
      mustChangePassword: !!value.mustChangePassword,
      promptLibraryAccess: value.role === 'owner' && !!identity,
      identity,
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
  async logout() {
    this.generation++
    try {
      await request('/api/v1/auth/logout', {})
    } finally {
      setOperationScope()
    }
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
        connection: state.connected ? ('online' as const) : ('offline' as const),
      },
    ]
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
    cursor: string,
    signal: AbortSignal,
  ): Promise<CatalogPage> {
    check(scope)
    const params = new URLSearchParams({
      kind: query.archived ? 'archived' : 'catalog',
      search: query.search,
      cursor,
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
