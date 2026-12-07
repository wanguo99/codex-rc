import { ApiError, bindCentralDevice, request, opaqueId } from '../api'
import {
  normalizeThread,
  normalizeHistoryPage,
  normalizeActivityPage,
  normalizeItemContent,
  normalizePendingRequests,
} from '../types'
import type { components } from '../generated-central-api'
import { parseVersions, subscribeEvents } from './events'
import type { InteractionSnapshot, WorkspaceAdapter, AuthState, LoginInput, WorkspaceEvent } from './ports'
import type { CatalogQuery, CatalogPage, EnvironmentCatalogResult } from '../domain/environment'
import type { EnvironmentScope, SessionRef, IdentityContext } from '../domain/scope'
import type { Organization, PreferenceSnapshot } from '../domain/preferences'
import { normalizeTagPreferences } from '../sessionTags'
import {
  parseOperationState,
  type CommandControl,
  type CommandRecord,
  type SessionCommand,
  type OperationHistoryQuery,
} from '../domain/operation'
import type { HistoryPage, Answer } from '../domain/session'
import {
  lifecycleSubject,
  type BatchLifecycleAction,
  type LifecycleBatchItem,
  type LifecycleBatchResult,
  type LifecycleCommand,
  type LifecycleRecord,
  deleteBlockMessage,
  type LifecycleSubject,
} from '../domain/lifecycle'
type Schema<T extends keyof components['schemas']> = components['schemas'][T]
const get = <T>(path: string, signal: AbortSignal) => request<T>('/api/v2' + path, undefined, 'GET', signal)
const targetPath = (target: string) => '/targets/' + encodeURIComponent(target)
function lifecycleRecord(
  value: Schema<'OperationView'>,
  id: string,
  subject: LifecycleSubject,
): LifecycleRecord {
  if (
    value.targetId !== subject.target ||
    value.operationId.replaceAll('-', '') !== id.replaceAll('-', '') ||
    (subject.threadId === null
      ? !(value.state === 'unknown' && value.threadId === null) &&
        (value.action !== 'create' ||
          (value.state === 'confirmed' ? !value.threadId : value.threadId !== null))
      : value.threadId !== subject.threadId)
  )
    throw new Error('操作记录范围不匹配。')
  return {
    id,
    state: parseOperationState(value.state),
    reviewed: value.reviewed,
    resourceId: value.threadId ?? undefined,
    message: value.state === 'rejected' ? deleteBlockMessage(value.deleteBlock) : undefined,
  }
}
function preferenceSnapshot(value: Schema<'PreferenceView'>): PreferenceSnapshot {
  return {
    target: value.targetId,
    epoch: value.epoch,
    scope: value.scope ?? null,
    revision: value.revision,
    writable: value.writable,
    temporary: !value.writable && !value.scope,
    data: {
      pins: value.data.pins ?? [],
      manualOrder: value.data.manualOrder ?? [],
      seen: value.data.seen ?? {},
      ...normalizeTagPreferences(value.data),
    },
  }
}
const centralPreferences = {
  async readPreferences(scope: EnvironmentScope, signal: AbortSignal) {
    return preferenceSnapshot(
      await get<Schema<'PreferenceView'>>(targetPath(scope.target) + '/preferences', signal),
    )
  },
  async writePreferences(current: PreferenceSnapshot, data: Organization) {
    if (!current.writable || !current.scope) throw new Error('偏好暂不可写入。')
    return preferenceSnapshot(
      await request<Schema<'PreferenceView'>>(
        '/api/v2' + targetPath(current.target) + '/preferences',
        { connectionEpoch: current.epoch, scope: current.scope, revision: current.revision, data },
        'PATCH',
      ),
    )
  },
}
export class CentralAdapter implements WorkspaceAdapter {
  readonly environmentLabels = true
  readonly archivedHistorySearch = true
  readonly lifecycleBatchLimit = 20
  readonly passwordEndpoint = '/api/v2/auth/password'
  readonly promptEndpoint = '/api/v2/prompts' as const
  private generation = 0
  readPreferences = centralPreferences.readPreferences
  writePreferences = centralPreferences.writePreferences
  async identity(signal: AbortSignal): Promise<AuthState> {
    const generation = this.generation
    const value = await get<Schema<'SessionView'>>('/auth/session', signal)
    signal.throwIfAborted()
    if (generation !== this.generation) throw new Error('登录会话已变化。')
    const identity =
      value.authenticated && value.user && value.workspace && value.deviceId
        ? {
            mode: 'central' as const,
            principalId: value.user.id,
            workspaceId: value.workspace.id,
            deviceId: value.deviceId,
            generation,
          }
        : null
    bindCentralDevice(value.deviceId ?? null)
    return {
      authenticated: value.authenticated,
      method: 'password',
      mustChangePassword: !!value.mustChangePassword,
      promptLibraryAccess: !!identity,
      manageThreads: !!identity && !value.mustChangePassword,
      deleteThreads: !!identity && !value.mustChangePassword,
      tabSessions: value.tabSessions === true,
      supportTickets: value.supportTickets === true,
      accountTickets: value.accountTickets === true,
      accountRecovery: value.accountRecovery === true,
      publicRegistration: value.publicRegistration === true,
      canOffboard: value.canOffboard === true,
      rememberDays: value.rememberDays ?? 30,
      randomInitialPassword: value.initialPasswordPolicy === 'random',
      identity,
      account:
        identity && value.user
          ? {
              name: value.user.username,
              roleLabel: value.user.platformRole === 'admin' ? '平台管理员' : '普通用户',
              workspace: value.workspace?.label,
              canDevices: true,
              platformAdmin: value.user.platformRole === 'admin',
            }
          : undefined,
    }
  }
  async login(input: LoginInput) {
    this.generation++
    await request('/api/v2/auth/login', input)
  }
  clearIdentity() {
    this.generation++
    bindCentralDevice(null)
  }
  async listEnvironments(signal: AbortSignal) {
    const result = await get<Schema<'TargetList'>>('/targets', signal)
    return result.items.map((target) => ({
      target: target.id,
      label: target.label,
      manageable: target.manageable ?? false,
      connection: target.connectionState ?? ('unknown' as const),
    }))
  }
  async scanCatalog(scope: EnvironmentScope) {
    const result = await request<Schema<'TargetScan'>>('/api/v2' + targetPath(scope.target) + '/scan', {})
    if (result.targetId !== scope.target || result.epoch !== scope.epoch)
      throw new Error('扫描期间运行环境连接已变化。')
  }
  async loadCatalog(query: CatalogQuery, signal: AbortSignal): Promise<EnvironmentCatalogResult[]> {
    const params = new URLSearchParams({ search: query.search, archived: String(query.archived) })
    const result = await get<Schema<'CatalogView'>>('/threads?' + params, signal)
    return result.items.map((group) => {
      const page = group.page
      if (!group.available || !page || page.targetId !== group.targetId || !page.epoch)
        return { kind: 'unavailable', target: group.targetId }
      return {
        kind: 'ready',
        page: {
          target: group.targetId,
          epoch: page.epoch,
          rows: page.threads.map(normalizeThread),
          nextCursor: page.nextCursor ?? null,
          loadedIds: page.loadedIds,
          loadedComplete: page.loadedComplete,
        },
      }
    })
  }
  private async targetPage(target: string, query: CatalogQuery, cursor: string | null, signal: AbortSignal) {
    const params = new URLSearchParams({ search: query.search, archived: String(query.archived) })
    if (cursor !== null) params.set('cursor', cursor)
    const page = await get<Schema<'TargetPage'>>(targetPath(target) + '/threads?' + params, signal)
    if (page.targetId !== target || !page.epoch) throw new Error('会话连接已变化。')
    return {
      target,
      epoch: page.epoch,
      rows: page.threads.map(normalizeThread),
      nextCursor: page.nextCursor ?? null,
      loadedIds: page.loadedIds,
      loadedComplete: page.loadedComplete,
    }
  }
  async loadInitialCatalog(
    targets: string[],
    query: CatalogQuery,
    signal: AbortSignal,
    ready: (page: CatalogPage) => Promise<void>,
  ): Promise<EnvironmentCatalogResult[]> {
    const queue = targets.values()
    const results: EnvironmentCatalogResult[] = []
    const read = async () => {
      for (const target of queue) {
        signal.throwIfAborted()
        let page: CatalogPage
        try {
          page = await this.targetPage(target, query, null, signal)
        } catch (error) {
          if (signal.aborted || (error instanceof ApiError && error.status === 401)) throw error
          results.push({ target, kind: 'unavailable' })
          continue
        }
        await ready(page)
        results.push({ kind: 'ready', page })
      }
    }
    await Promise.all(Array.from({ length: Math.min(3, targets.length) }, read))
    return results
  }
  async readCatalogPage(
    scope: EnvironmentScope,
    query: CatalogQuery,
    cursor: string | null,
    signal: AbortSignal,
  ): Promise<CatalogPage> {
    const page = await this.targetPage(scope.target, query, cursor, signal)
    if (page.epoch !== scope.epoch) throw new Error('会话连接已变化。')
    return page
  }
  async readLifecyclePermissions(scope: EnvironmentScope, signal: AbortSignal) {
    const environments = await this.listEnvironments(signal)
    const permitted = environments.some(
      (env) => env.target === scope.target && env.manageable && env.connection === 'online',
    )
    if (permitted) await this.readPendingIndex(scope, signal)
    return { manage: permitted, create: permitted, delete: permitted }
  }
  async readResumeSocket(scope: EnvironmentScope, signal: AbortSignal) {
    const status = await get<Schema<'ConnectionStatus'>>(targetPath(scope.target) + '/status', signal)
    if (
      status.targetId !== scope.target ||
      status.binding?.targetId !== scope.target ||
      !status.binding.socketPath
    )
      throw new Error('运行环境连接已变化或 Socket 不可用。')
    await this.readPendingIndex(scope, signal)
    return status.binding.socketPath
  }
  async searchHistory(
    ref: SessionRef,
    query: { text: string; cursor: string | null; archived: boolean },
    signal: AbortSignal,
  ) {
    const result = await request<Schema<'HistorySearchPage'>>(
      '/api/v2' + targetPath(ref.target) + '/threads/' + encodeURIComponent(ref.threadId) + '/history-search',
      { query: query.text, cursor: query.cursor, archived: query.archived },
      'POST',
      signal,
    )
    await this.readPendingIndex(ref, signal)
    return result
  }
  async readSessionDetails(ref: SessionRef, signal: AbortSignal) {
    const result = await get<Schema<'TargetDetails'>>(
      targetPath(ref.target) + '/threads/' + encodeURIComponent(ref.threadId) + '/details',
      signal,
    )
    if (
      result.targetId !== ref.target ||
      result.epoch !== ref.epoch ||
      result.threadId !== ref.threadId ||
      result.thread.id !== ref.threadId
    )
      throw new Error('会话连接已变化。')
    return {
      children: result.children?.items ?? [],
      goal: result.goal?.goal ?? null,
      unavailable: !result.children || !result.goal,
    }
  }
  async readDirectories(scope: EnvironmentScope, cursor: string | null, signal: AbortSignal) {
    const query = cursor ? '?' + new URLSearchParams({ cursor }) : ''
    const result = await get<Schema<'DirectoryCandidates'>>(
      targetPath(scope.target) + '/directories' + query,
      signal,
    )
    if (result.targetId !== scope.target || result.epoch !== scope.epoch)
      throw new Error('运行环境连接已变化。')
    if (cursor && result.nextCursor === cursor) throw new Error('目录分页未推进。')
    return {
      ...scope,
      items: result.paths.map((cwd) => ({ id: cwd, cwd })),
      nextCursor: result.nextCursor,
      complete: !result.nextCursor,
    }
  }
  async readLifecycleOperations(subject: LifecycleSubject, signal: AbortSignal) {
    const query = subject.threadId === null ? '' : '?' + new URLSearchParams({ threadId: subject.threadId })
    const result = await get<Schema<'OperationList'>>(
      targetPath(subject.target) + '/operations' + query,
      signal,
    )
    return result.items
      .filter((item) => item.threadId === subject.threadId)
      .map((item) => lifecycleRecord(item, item.operationId, subject))
  }
  async readLifecycleOperation(subject: LifecycleSubject, id: string, signal: AbortSignal) {
    const value = await get<Schema<'OperationView'>>(
      targetPath(subject.target) + '/operations/' + encodeURIComponent(id),
      signal,
    )
    return lifecycleRecord(value, id, subject)
  }
  async readOperationHistory(target: string, query: OperationHistoryQuery, signal: AbortSignal) {
    const { operationId, ...filters } = query
    const params = new URLSearchParams(Object.entries(filters).filter(([, value]) => !!value))
    const page = operationId
      ? {
          items: [
            await get<Schema<'OperationView'>>(
              targetPath(target) + '/operations/' + encodeURIComponent(operationId),
              signal,
            ),
          ],
          nextCursor: null,
        }
      : await get<Schema<'OperationHistory'>>(targetPath(target) + '/operation-history?' + params, signal)
    if (
      page.items.some(
        (item) =>
          item.targetId !== target ||
          (query.threadId && item.threadId !== query.threadId) ||
          (operationId &&
            item.operationId.replaceAll('-', '') !== operationId.toLowerCase().replaceAll('-', '')),
      )
    )
      throw new Error('操作记录范围不匹配。')
    return {
      nextCursor: page.nextCursor ?? null,
      items: page.items.map((item) => ({
        ...lifecycleRecord(item, item.operationId, { target, threadId: item.threadId }),
        target,
        threadId: item.threadId,
        action: item.action,
        updatedAt: item.updatedAt,
      })),
    }
  }
  async submitLifecycle(command: LifecycleCommand, onId: (id: string) => void) {
    const { scope, kind } = command
    const subject = lifecycleSubject(command)
    const id = opaqueId()
    let path = '/api/v2' + targetPath(scope.target) + '/threads'
    if (subject.threadId !== null) path += '/' + encodeURIComponent(subject.threadId)
    if (kind !== 'create' && kind !== 'delete') path += '/' + kind
    const fields =
      kind === 'create'
        ? { cwd: command.directoryId }
        : kind === 'rename'
          ? { name: command.name.trim(), archived: command.archived }
          : kind === 'delete'
            ? { confirmId: command.confirmId, archived: command.archived }
            : {}
    onId(id)
    const result = await request<Schema<'OperationView'>>(
      path,
      { ...fields, operationId: id, connectionEpoch: scope.epoch },
      kind === 'delete' ? 'DELETE' : 'POST',
    )
    if (result.action !== kind) throw new Error('操作类型不匹配。')
    return lifecycleRecord(result, id, subject)
  }
  async submitLifecycleBatch(
    scope: EnvironmentScope,
    action: BatchLifecycleAction,
    items: LifecycleBatchItem[],
  ): Promise<LifecycleBatchResult[]> {
    const body: Schema<'BatchBody'> = { connectionEpoch: scope.epoch, action, items, confirmed: true }
    const result = await request<Schema<'BatchResult'>>('/api/v2' + targetPath(scope.target) + '/batch', body)
    if (
      result.targetId !== scope.target ||
      result.epoch !== scope.epoch ||
      result.items.length !== items.length ||
      result.items.some(
        (item, index) =>
          item.threadId !== items[index].threadId ||
          item.operationId.replaceAll('-', '') !== items[index].operationId.replaceAll('-', ''),
      )
    )
      throw new Error('批量操作结果范围不匹配，请核对原操作。')
    return result.items.map((item, index) => ({
      threadId: item.threadId,
      id: items[index].operationId,
      state: item.state === 'skipped' ? item.state : parseOperationState(item.state),
      message: item.state === 'rejected' ? deleteBlockMessage(item.deleteBlock) : undefined,
    }))
  }
  async readTranscript(
    ref: SessionRef,
    query: { archived: boolean; cursor?: string },
    signal: AbortSignal,
  ): Promise<HistoryPage> {
    const path = targetPath(ref.target) + '/threads/' + encodeURIComponent(ref.threadId)
    const params = new URLSearchParams({
      archived: String(query.archived),
      ...(query.cursor ? { cursor: query.cursor } : {}),
    })
    const page = await get<Schema<'TargetTranscript'>>(path + '/transcript?' + params, signal)
    if (page.targetId !== ref.target || page.epoch !== ref.epoch || page.threadId !== ref.threadId)
      throw new Error('会话连接已变化。')
    return normalizeHistoryPage(page)
  }
  async readActivity(
    ref: SessionRef,
    turnId: string,
    query: { archived: boolean; cursor?: string },
    signal: AbortSignal,
  ) {
    const path = targetPath(ref.target) + '/threads/' + encodeURIComponent(ref.threadId)
    const params = new URLSearchParams({
      limit: '30',
      archived: String(query.archived),
      ...(query.cursor ? { cursor: query.cursor } : {}),
    })
    const page = await get<Schema<'ActivityPage'>>(
      path + '/turns/' + encodeURIComponent(turnId) + '/activity?' + params,
      signal,
    )
    await this.readPendingIndex(ref, signal)
    return normalizeActivityPage(page)
  }
  async readItemContent(
    ref: SessionRef,
    turnId: string,
    itemId: string,
    query: { archived: boolean; field: 'text' | 'output'; offset: number },
    signal: AbortSignal,
  ) {
    const path = targetPath(ref.target) + '/threads/' + encodeURIComponent(ref.threadId)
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
    await this.readPendingIndex(ref, signal)
    return normalizeItemContent(page)
  }
  async readInteractions(ref: SessionRef, signal: AbortSignal): Promise<InteractionSnapshot> {
    // Keep the two target-budgeted reads sequential, but fetch the independent
    // operation journal and environment authorization concurrently.
    const read = async () => {
      const result = await get<Schema<'InteractionView'>>(
        targetPath(ref.target) + '/threads/' + encodeURIComponent(ref.threadId) + '/interactions',
        signal,
      )
      if (result.targetId !== ref.target || result.epoch !== ref.epoch || result.threadId !== ref.threadId)
        throw new Error('交互请求归属已变化。')
      await this.readThreadControl(ref, signal)
      return result
    }
    const [result, operations, environments] = await Promise.all([
      read(),
      this.readThreadOperations(ref, signal),
      this.listEnvironments(signal),
    ])
    const permitted = environments.some(
      (env) => env.target === ref.target && env.manageable && env.connection === 'online',
    )
    return {
      attached: result.attached,
      pendingUncertain: result.pendingUncertain,
      needsAttention: result.needsAttention,
      permitted,
      messagePermitted: permitted,
      pending: normalizePendingRequests(result.pending),
      operations,
    }
  }
  async submitInteraction(
    ref: SessionRef,
    key: string,
    answer: Answer,
    onId: (id: string) => void,
  ): Promise<CommandRecord> {
    const id = opaqueId()
    onId(id)
    const result = await request<Schema<'OperationView'>>(
      '/api/v2' +
        targetPath(ref.target) +
        '/threads/' +
        encodeURIComponent(ref.threadId) +
        '/interactions/' +
        encodeURIComponent(key) +
        '/responses',
      { ...answer, operationId: id, connectionEpoch: ref.epoch },
    )
    if (
      result.targetId !== ref.target ||
      result.threadId !== ref.threadId ||
      result.operationId.replaceAll('-', '') !== id.replaceAll('-', '') ||
      result.action !== 'interaction'
    )
      throw new Error('交互操作归属不匹配。')
    return { id, state: parseOperationState(result.state), reviewed: result.reviewed }
  }
  private async readThreadControl(ref: SessionRef, signal: AbortSignal) {
    const base = targetPath(ref.target)
    const value = await get<Schema<'ControlView'>>(
      base + '/threads/' + encodeURIComponent(ref.threadId) + '/control',
      signal,
    )
    if (value.targetId !== ref.target || value.epoch !== ref.epoch || value.thread.id !== ref.threadId)
      throw new Error('会话连接已变化。')
    return normalizeThread(value.thread)
  }
  private async readThreadOperations(ref: SessionRef, signal: AbortSignal) {
    const records = await get<Schema<'OperationList'>>(
      targetPath(ref.target) + '/operations?' + new URLSearchParams({ threadId: ref.threadId }),
      signal,
    )
    return records.items
      .filter((item) => item.targetId === ref.target && item.threadId === ref.threadId)
      .map((item) => ({
        id: item.operationId,
        state: parseOperationState(item.state),
        reviewed: item.reviewed,
      }))
  }
  async readCommandControl(ref: SessionRef, signal: AbortSignal): Promise<CommandControl> {
    const thread = await this.readThreadControl(ref, signal)
    const operations = await this.readThreadOperations(ref, signal)
    const environments = await this.listEnvironments(signal)
    return {
      thread,
      settingsPermitted: environments.some(
        (env) => env.target === ref.target && env.manageable && env.connection === 'online',
      ),
      approvalPermitted: environments.some(
        (env) => env.target === ref.target && env.manageable && env.connection === 'online',
      ),
      permitted: environments.some(
        (env) => env.target === ref.target && env.manageable && env.connection === 'online',
      ),
      operations,
    }
  }
  async reviewOperation(ref: LifecycleSubject, id: string, signal: AbortSignal): Promise<CommandRecord> {
    const current = await this.readLifecycleOperation(ref, id, signal)
    if (signal.aborted) throw new Error('操作核对已取消。')
    if (current.state === 'confirmed' || current.state === 'rejected' || current.reviewed) return current
    if (current.state !== 'unknown') throw new Error('操作仍在提交或等待确认。')
    const result = await request<Schema<'OperationView'>>(
      '/api/v2' + targetPath(ref.target) + '/operations/' + encodeURIComponent(id) + '/review',
      {},
    )
    const reviewed = lifecycleRecord(result, id, ref)
    if (reviewed.state !== 'unknown' || !reviewed.reviewed) throw new Error('操作核对响应不匹配。')
    return reviewed
  }
  async readCommand(ref: SessionRef, id: string, signal: AbortSignal): Promise<CommandRecord> {
    const result = await get<Schema<'OperationView'>>(
      targetPath(ref.target) + '/operations/' + encodeURIComponent(id),
      signal,
    )
    if (
      result.targetId !== ref.target ||
      result.threadId !== ref.threadId ||
      result.operationId.replaceAll('-', '') !== id.replaceAll('-', '')
    )
      throw new Error('操作记录不匹配。')
    return { id, state: parseOperationState(result.state), reviewed: result.reviewed }
  }
  async submitCommand(
    ref: SessionRef,
    command: SessionCommand,
    onId: (id: string) => void,
  ): Promise<CommandRecord> {
    const id = opaqueId()
    onId(id)
    const base = '/api/v2' + targetPath(ref.target) + '/threads/' + encodeURIComponent(ref.threadId)
    const kind = command.kind
    const wire =
      command.kind === 'message' || command.kind === 'interrupt'
        ? {
            path: base + (command.kind === 'message' ? '/messages' : '/interrupt'),
            method: 'POST',
            body: Object.fromEntries(Object.entries(command).filter(([key]) => key !== 'kind')),
          }
        : {
            path: base + '/settings',
            method: 'PATCH',
            body: Object.fromEntries(Object.entries(command).filter(([key]) => key !== 'kind')),
          }
    const result = await request<Schema<'OperationView'>>(
      wire.path,
      { ...wire.body, operationId: id, connectionEpoch: ref.epoch },
      wire.method,
    )
    if (
      result.targetId !== ref.target ||
      result.threadId !== ref.threadId ||
      result.operationId.replaceAll('-', '') !== id.replaceAll('-', '') ||
      result.action !== kind
    )
      throw new Error('操作确认范围不匹配。')
    return { id, state: parseOperationState(result.state), reviewed: result.reviewed }
  }
  async readModels(ref: SessionRef, signal: AbortSignal) {
    const result = await get<Schema<'ModelsResponse'>>(
      targetPath(ref.target) + '/threads/' + encodeURIComponent(ref.threadId) + '/models',
      signal,
    )
    await this.readPendingIndex(ref, signal)
    return result
  }
  async readProfiles(ref: SessionRef, signal: AbortSignal) {
    const result = await get<Schema<'PermissionProfilesResponse'>>(
      targetPath(ref.target) + '/threads/' + encodeURIComponent(ref.threadId) + '/permission-profiles',
      signal,
    )
    await this.readPendingIndex(ref, signal)
    return result
  }
  async readLimits(scope: EnvironmentScope, signal: AbortSignal) {
    const result = await get<Schema<'LimitsResponse'>>(targetPath(scope.target) + '/limits', signal)
    await this.readPendingIndex(scope, signal)
    return result
  }
  async readPendingIndex(scope: EnvironmentScope, signal: AbortSignal) {
    const response = await get<Schema<'PendingIndex'>>(targetPath(scope.target) + '/pending', signal)
    if (response.targetId !== scope.target || response.epoch !== scope.epoch)
      throw new Error('会话连接已变化。')
    return { ...scope, revision: response.revision, complete: response.complete, items: response.items }
  }
  subscribe(identity: IdentityContext, listener: (event: WorkspaceEvent) => void) {
    return subscribeEvents(
      '/api/v2/events',
      ['codex-rc-v2', 'device.' + identity.deviceId],
      (value) => {
        if (!value || typeof value !== 'object') return null
        const event = value as Record<string, unknown>
        return event.type === 'targets.changed' &&
          (event.schemaVersion === undefined || event.schemaVersion === 2)
          ? parseVersions(event.targets)
          : null
      },
      listener,
    )
  }
}
