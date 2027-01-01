import { detectReplacement, notifyLoginChange, rememberDevice } from '../browserLogin'
import type { ContentField, TaskSection } from '../domain/session'
import {
  ApiError,
  getWhenAvailable,
  InteractionDenied,
  request,
  opaqueId,
  uploadFile,
  type ApiSchema as Schema,
} from '../api'
import { InteractionUnavailable, validContextVersion } from '../interactionWindows'
import type { ResumeEndpoint } from '../terminalResume'
import {
  normalizeThread,
  normalizeHistoryPage,
  normalizeActivityPage,
  normalizeItemContent,
  normalizePendingRequests,
} from '../types'
import { operationRecord, lifecycleRecord, batchResults, type OperationView } from './operationReceipts'
import { parseVersions, subscribeEvents } from './events'
import type {
  InteractionSnapshot,
  TranscriptQuery,
  WorkspaceAdapter,
  AuthState,
  IdentityPort,
  LoginInput,
  WorkspaceEvent,
} from './ports'
import { mergeActiveCatalog, type CatalogQuery, type CatalogPage } from '../domain/environment'
import type { EnvironmentScope, SessionRef, IdentityContext } from '../domain/scope'
import type { Organization, PreferenceSnapshot, SessionOrder } from '../domain/preferences'
import {
  operationSettled,
  sameOperationId,
  type CommandControl,
  type CommandRecord,
  type SessionCommand,
  type OperationHistoryItem,
  type OperationHistoryQuery,
} from '../domain/operation'
import type { HistoryPage, Answer, SessionTimes } from '../domain/session'
import {
  lifecycleSubject,
  type DirectoryTreeQuery,
  type LifecycleBatch,
  type LifecycleCommand,
  type LifecycleSubject,
} from '../domain/lifecycle'

const get = <T>(path: string, signal: AbortSignal) => request<T>('/api/v2' + path, undefined, 'GET', signal)
const getWorkspace = <T>(path: string, signal: AbortSignal, onBusy?: () => void) =>
  getWhenAvailable<T>('/api/v2' + path, signal, onBusy)
const CATALOG_PAGE_SIZE = 30
export const targetPath = (target: string) => '/targets/' + encodeURIComponent(target)
export const threadPath = (ref: SessionRef) =>
  targetPath(ref.target) + '/threads/' + encodeURIComponent(ref.threadId)
function checkThread(
  ref: SessionRef,
  value: { targetId: string; epoch: string; threadId: string },
  message = '会话连接已变化。',
) {
  if (value.targetId !== ref.target || value.epoch !== ref.epoch || value.threadId !== ref.threadId)
    throw new Error(message)
}
const operationPath = (target: string, id: string) =>
  targetPath(target) + '/operations/' + encodeURIComponent(id)
export const readOperation = (target: string, id: string, signal: AbortSignal) =>
  request<OperationView>('/api/v2' + operationPath(target, id), undefined, 'GET', signal, false)

export async function reviewOperation(
  ref: OperationHistoryItem,
  signal: AbortSignal,
): Promise<CommandRecord> {
  const { id } = ref
  const current = lifecycleRecord(await readOperation(ref.target, id, signal), id, ref)
  if (signal.aborted) throw new Error('操作核对已取消。')
  if (!ref.action || current.action !== ref.action) throw new Error('操作记录范围不匹配。')
  if (operationSettled(current)) return current
  if (current.state !== 'unknown') throw new Error('操作仍在提交或等待确认。')
  const result = await request<OperationView>('/api/v2' + operationPath(ref.target, id) + '/review', {})
  const reviewed = lifecycleRecord(result, id, ref)
  if (reviewed.state !== 'unknown' || !reviewed.reviewed || reviewed.action !== ref.action)
    throw new Error('操作核对响应不匹配。')
  return reviewed
}

export async function submitOperation(
  path: string,
  scope: EnvironmentScope,
  fields: object,
  onId: (id: string) => void,
  method = 'POST',
) {
  const id = opaqueId()
  onId(id)
  const value = await request<OperationView>(
    path,
    { ...fields, operationId: id, connectionEpoch: scope.epoch },
    method,
    AbortSignal.timeout(60_000),
  )
  return { id, value }
}
function preferenceSnapshot(value: Schema<'PreferenceView'>): PreferenceSnapshot {
  return {
    target: value.targetId,
    epoch: value.epoch,
    scope: value.scope ?? null,
    revision: value.revision,
    writable: value.writable,
    temporary: !value.writable && !value.scope,
    manualRanks: value.manualRanks,
    data: {
      pins: value.data.pins ?? [],
      manualOrder: value.data.manualOrder ?? [],
      seen: value.data.seen ?? {},
    },
  }
}
export class ApiV2Adapter implements WorkspaceAdapter, IdentityPort {
  readonly lifecycleBatchLimit = 20
  readonly passwordEndpoint = '/api/v2/auth/password'
  readonly promptEndpoint = '/api/v2/prompts' as const
  async readPreferences(scope: EnvironmentScope, signal: AbortSignal) {
    return preferenceSnapshot(
      await getWorkspace<Schema<'PreferenceView'>>(targetPath(scope.target) + '/preferences', signal),
    )
  }
  async writePreferences(current: PreferenceSnapshot, data: Organization) {
    if (!current.writable || !current.scope) throw new Error('偏好暂不可写入。')
    return preferenceSnapshot(
      await request<Schema<'PreferenceView'>>(
        '/api/v2' + targetPath(current.target) + '/preferences',
        { connectionEpoch: current.epoch, scope: current.scope, revision: current.revision, data },
        'PATCH',
      ),
    )
  }
  async writeSessionOrder(pinned: boolean, order: SessionOrder) {
    const targets = Array.from(order, ([view, positions]) => {
      if (!view.writable || !view.scope) throw new Error('偏好暂不可写入。')
      return {
        targetId: view.target,
        connectionEpoch: view.epoch,
        scope: view.scope,
        revision: view.revision,
        positions,
      }
    })
    const saved = await request<Schema<'PreferenceView'>[]>(
      '/api/v2/session-order',
      { pinned, targets } satisfies Schema<'SessionOrderWrite'>,
      'PATCH',
      AbortSignal.timeout(30_000),
    )
    return saved.map(preferenceSnapshot)
  }
  async identity(signal: AbortSignal): Promise<AuthState> {
    // Serialize the initial Set-Cookie across same-origin pages. All later
    // login decisions are independently serialized in the database.
    const read = () => request<Schema<'SessionView'>>('/api/v2/auth/session', undefined, 'GET', signal, false)
    const value = await navigator.locks.request('codex-rc.browser', { signal }, read)
    signal.throwIfAborted()
    const identity =
      value.authenticated === true &&
      typeof value.user?.id === 'string' &&
      !!value.user.id &&
      typeof value.workspace?.id === 'string' &&
      !!value.workspace.id &&
      typeof value.deviceId === 'string' &&
      !!value.deviceId
        ? {
            principalId: value.user.id,
            workspaceId: value.workspace.id,
            deviceId: value.deviceId,
            generation: 0,
          }
        : null
    if (value.authenticated !== false && !identity) throw new Error('暂时无法核验登录')
    detectReplacement(identity?.deviceId)
    return {
      authenticated: value.authenticated,
      mustChangePassword: !!value.mustChangePassword,
      promptLibraryAccess: !!identity,
      manageThreads: !!identity && !value.mustChangePassword,
      deleteThreads: !!identity && !value.mustChangePassword,
      accountTickets: value.accountTickets === true,
      accountRecovery: value.accountRecovery === true,
      publicRegistration: value.publicRegistration === true,
      manageUpdates: value.manageUpdates === true,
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
              canChangePassword: true,
              platformAdmin: value.user.platformRole === 'admin',
            }
          : undefined,
    }
  }
  async login(input: LoginInput) {
    await request('/api/v2/auth/login', input)
    rememberDevice(null)
    notifyLoginChange()
  }
  async listEnvironments(signal: AbortSignal) {
    const result = await get<Schema<'TargetList'>>('/targets', signal)
    return result.items.map((target) => ({
      target: target.id,
      label: target.label,
      configRevision: target.configRevision,
      manageable: target.manageable ?? false,
      terminalRestricted: target.terminalRestricted,
      connection: target.connectionState ?? ('unknown' as const),
    }))
  }
  async scanCatalog(scope: EnvironmentScope) {
    const result = await request<Schema<'TargetScan'>>('/api/v2' + targetPath(scope.target) + '/scan', {})
    if (result.targetId !== scope.target || result.epoch !== scope.epoch)
      throw new Error('扫描期间连接已变化。')
  }
  private async targetPage(target: string, query: CatalogQuery, cursor: string | null, signal: AbortSignal) {
    const params = new URLSearchParams({
      search: query.search,
      archived: String(query.archived),
      limit: String(CATALOG_PAGE_SIZE),
    })
    if (cursor !== null) params.set('cursor', cursor)
    const page = await getWorkspace<Schema<'TargetPage'>>(targetPath(target) + '/threads?' + params, signal)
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
  async readActiveCatalog(target: string, signal: AbortSignal): Promise<CatalogPage> {
    const page = await getWorkspace<Schema<'TargetPage'>>(targetPath(target) + '/active-threads', signal)
    if (page.targetId !== target || !page.epoch || page.nextCursor !== null)
      throw new Error('活跃会话范围已变化。')
    const loaded = new Set(page.loadedIds)
    if (page.threads.some((row) => !loaded.has(row.id)) || loaded.size !== page.threads.length)
      throw new Error('活跃会话目录不完整。')
    return {
      target,
      epoch: page.epoch,
      rows: page.threads.map(normalizeThread),
      loadedIds: page.loadedIds,
      loadedComplete: page.loadedComplete,
      nextCursor: null,
    }
  }
  private async searchPage(target: string, query: CatalogQuery, cursor: string | null, signal: AbortSignal) {
    // Native title hits and the general catalog have independently signed cursors.
    // Never reuse one with the other query, or restart an exhausted stream.
    const [titleCursor, listCursor]: [string | null, string | null] = cursor
      ? JSON.parse(cursor)
      : [null, null]
    const terms = query.search.split(/\s+/).sort((a, b) => b.length - a.length)
    const [indexed, catalog] = await Promise.all([
      !cursor || titleCursor
        ? this.targetPage(target, { ...query, search: terms[0] }, titleCursor, signal)
        : null,
      !cursor || listCursor ? this.targetPage(target, { ...query, search: '' }, listCursor, signal) : null,
    ])
    const page = indexed && catalog ? mergeActiveCatalog(indexed, catalog) : (indexed ?? catalog)
    if (!page) throw new Error('会话搜索分页已失效')
    const next = [indexed?.nextCursor ?? null, catalog?.nextCursor ?? null]
    return {
      ...page,
      nextCursor: next.some(Boolean) ? JSON.stringify(next) : null,
      indexedHits: terms.length === 1 ? indexed?.rows.map((row) => row.id) : undefined,
    }
  }
  readTargetCatalog(target: string, query: CatalogQuery, signal: AbortSignal): Promise<CatalogPage> {
    return query.search
      ? this.searchPage(target, query, null, signal)
      : this.targetPage(target, query, null, signal)
  }
  async readCatalogPage(
    scope: EnvironmentScope,
    query: CatalogQuery,
    cursor: string | null,
    signal: AbortSignal,
  ): Promise<CatalogPage> {
    const page =
      cursor && query.search
        ? await this.searchPage(scope.target, query, cursor, signal)
        : await this.targetPage(scope.target, query, cursor, signal)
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
  async readResumeEndpoint(scope: EnvironmentScope, signal: AbortSignal): Promise<ResumeEndpoint> {
    const status = await get<Schema<'ConnectionStatus'>>(targetPath(scope.target) + '/status', signal)
    if (
      status.targetId !== scope.target ||
      status.binding?.targetId !== scope.target ||
      !status.binding.socketPath
    )
      throw new Error('连接已变化或 Socket 不可用。')
    const { sshPlatform, socketPath } = status.binding
    await this.readPendingIndex(scope, signal)
    if (sshPlatform === 'windows' && socketPath === 'windows-default') return { kind: 'windows-default' }
    if (sshPlatform !== 'windows' && socketPath.startsWith('/')) return { kind: 'unix', path: socketPath }
    throw new Error('连接的 Socket 路径无效。')
  }
  async searchHistory(
    ref: SessionRef,
    query: { text: string; cursor: string | null; archived: boolean; keywords?: boolean },
    signal: AbortSignal,
  ) {
    const result = await request<Schema<'HistorySearchPage'>>(
      '/api/v2' + threadPath(ref) + '/history-search',
      { query: query.text, cursor: query.cursor, archived: query.archived, keywords: query.keywords },
      'POST',
      signal,
    )
    await this.readPendingIndex(ref, signal)
    return result
  }
  async readChildTranscript(ref: SessionRef, child: string, cursor: string | null, signal: AbortSignal) {
    const path = threadPath(ref) + '/children/' + encodeURIComponent(child)
    const params = new URLSearchParams({ epoch: ref.epoch, ...(cursor ? { cursor } : {}) })
    const page = await get<Schema<'TargetTranscript'>>(path + '/transcript?' + params, signal)
    if (page.targetId !== ref.target || page.epoch !== ref.epoch || page.threadId !== child)
      throw new Error('子智能体连接已变化。')
    return normalizeHistoryPage(page)
  }
  async changeGoal(
    ref: SessionRef,
    change: import('../domain/session').GoalChange,
    onId: (id: string) => void,
  ) {
    const path = '/api/v2' + threadPath(ref) + '/goal'
    const { id, value } = await submitOperation(path, ref, change, onId, 'PATCH')
    return { ...operationRecord(value, id, ref, 'goal'), goalStart: value.goalStart ?? undefined }
  }
  async readCollaboration(ref: SessionRef, signal: AbortSignal) {
    const result = await get<Schema<'TargetCollaboration'>>(
      threadPath(ref) + '/collaboration?' + new URLSearchParams({ epoch: ref.epoch }),
      signal,
    )
    checkThread(ref, result)
    return result
  }
  async readSessionDetails(ref: SessionRef, signal: AbortSignal, section?: TaskSection) {
    const result = await get<Schema<'TargetDetails'>>(
      threadPath(ref) + '/details' + (section ? '?section=' + section : ''),
      signal,
    )
    checkThread(ref, result)
    if (result.thread.id !== ref.threadId) throw new Error('会话连接已变化。')
    return {
      children: result.children?.items ?? [],
      moreChildren: result.children?.more,
      hasGoals: !!result.goal,
      hasChildren: !!result.children,
      plan: result.plan,
      lastPlan: result.lastPlan,
      planConfirmedAt: result.planConfirmedAt,
      lastPlanConfirmedAt: result.lastPlanConfirmedAt,
      planReportId: result.thread.planReportId,
      planIssue: result.planIssue,
      proposal: result.proposal,
      proposalPending: result.proposalPending,
      adoptedProposal: result.adoptedProposal,
      attachmentSupported: result.goal?.attachmentSupported === true,
      creationModes: result.goal?.creationModes === true,
      goal: result.goal?.goal ?? null,
      unavailable: section ? section !== 'plan' && !result[section] : !result.children || !result.goal,
    }
  }
  async readCreationModels(scope: EnvironmentScope, signal: AbortSignal) {
    // This optional picker has its own retry button. Do not loop on a gateway failure.
    return request<Schema<'ModelsResponse'>>(
      '/api/v2' + targetPath(scope.target) + '/models?epoch=' + encodeURIComponent(scope.epoch),
      undefined,
      'GET',
      AbortSignal.any([signal, AbortSignal.timeout(15000)]),
      false,
    )
  }
  async readDirectories(scope: EnvironmentScope, cursor: string | null, signal: AbortSignal) {
    const query = cursor ? '?' + new URLSearchParams({ cursor }) : ''
    const result = await get<Schema<'DirectoryCandidates'>>(
      targetPath(scope.target) + '/directories' + query,
      signal,
    )
    if (result.targetId !== scope.target || result.epoch !== scope.epoch) throw new Error('连接已变化。')
    if (cursor && result.nextCursor === cursor) throw new Error('目录分页未推进。')
    return {
      ...scope,
      items: result.paths.map((cwd) => ({ id: cwd, cwd })),
      nextCursor: result.nextCursor,
      complete: !result.nextCursor,
    }
  }
  async createDirectory(
    scope: EnvironmentScope,
    input: { parent: string; name: string },
    signal: AbortSignal,
  ) {
    const result = await request<Schema<'DirectoryTreePage'>>(
      '/api/v2' + targetPath(scope.target) + '/directories',
      { connectionEpoch: scope.epoch, ...input } satisfies Schema<'CreateDirectoryBody'>,
      'POST',
      signal,
    )
    if (result.targetId !== scope.target || result.epoch !== scope.epoch)
      throw new Error('连接已变化，请刷新目录核对。')
    return { ...scope, ...result }
  }
  async browseDirectories(scope: EnvironmentScope, query: DirectoryTreeQuery, signal: AbortSignal) {
    const { directory, cursor } = query
    const result = await request<Schema<'DirectoryTreePage'>>(
      '/api/v2' + targetPath(scope.target) + '/directory-tree',
      { connectionEpoch: scope.epoch, directory, cursor } satisfies Schema<'DirectoryTreeBody'>,
      'POST',
      signal,
    )
    if (result.targetId !== scope.target || result.epoch !== scope.epoch) throw new Error('连接已变化。')
    if (cursor && result.nextCursor === cursor) throw new Error('目录分页未推进。')
    return {
      ...scope,
      cwd: result.cwd,
      breadcrumbs: result.breadcrumbs,
      items: result.items,
      selectionToken: result.selectionToken,
      nextCursor: result.nextCursor,
    }
  }
  async readDeleteDiagnostics(ref: SessionRef, archived: boolean, signal: AbortSignal) {
    const query = new URLSearchParams({ archived: String(archived), epoch: ref.epoch })
    const result = await get<Schema<'DeleteDiagnosticsView'>>(
      threadPath(ref) + '/delete-diagnostics?' + query,
      signal,
    )
    checkThread(ref, result, '会话或连接已变化。')
    return result
  }
  async readLifecycleOperations(subject: LifecycleSubject, signal: AbortSignal) {
    const query = subject.threadId === null ? '' : '?' + new URLSearchParams({ threadId: subject.threadId })
    const result = await get<Schema<'OperationList'>>(
      targetPath(subject.target) + '/operations' + query,
      signal,
    )
    return result.items
      .filter((item) =>
        subject.threadId === null ? item.action === 'create' : item.threadId === subject.threadId,
      )
      .map((item) => lifecycleRecord(item, item.operationId, subject))
  }
  async readLifecycleOperation(subject: LifecycleSubject, id: string, signal: AbortSignal) {
    const value = await readOperation(subject.target, id, signal)
    return lifecycleRecord(value, id, subject)
  }
  async readOperationHistory(target: string, query: OperationHistoryQuery, signal: AbortSignal) {
    const { operationId, ...filters } = query
    const params = new URLSearchParams(Object.entries(filters).filter(([, value]) => !!value))
    const page = operationId
      ? {
          items: [await readOperation(target, operationId, signal)],
          nextCursor: null,
        }
      : await get<Schema<'OperationHistory'>>(targetPath(target) + '/operation-history?' + params, signal)
    if (
      page.items.some(
        (item) =>
          item.targetId !== target ||
          (query.threadId && item.threadId !== query.threadId) ||
          (operationId && !sameOperationId(item.operationId, operationId.toLowerCase())),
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
    let path = '/api/v2' + targetPath(scope.target) + '/threads'
    if (subject.threadId !== null) path += '/' + encodeURIComponent(subject.threadId)
    if (kind !== 'create' && kind !== 'delete') path += '/' + kind
    const fields =
      kind === 'create'
        ? { cwd: command.directoryId, directoryToken: command.directoryToken }
        : kind === 'rename'
          ? { name: command.name.trim(), archived: command.archived }
          : kind === 'delete'
            ? {
                confirmId: command.confirmId,
                archived: command.archived,
                savedSideChatIds: command.savedSideChatIds,
              }
            : {}
    const { id, value } = await submitOperation(
      path,
      scope,
      fields,
      onId,
      kind === 'delete' ? 'DELETE' : 'POST',
    )
    if (value.action !== kind) throw new Error('操作类型不匹配。')
    return lifecycleRecord(value, id, subject)
  }
  async submitLifecycleBatch(batch: LifecycleBatch, archived: boolean) {
    const { target, epoch, batchId, action, items } = batch
    const body = {
      connectionEpoch: epoch,
      batchId,
      action,
      items: items.map((item) => ({ ...item, archived })),
      confirmed: true as const,
    }
    const result = await request<Schema<'BatchResult'>>(
      '/api/v2' + targetPath(target) + '/batch',
      body satisfies Schema<'BatchBody'>,
      'POST',
      AbortSignal.timeout(100_000),
    )
    return batchResults(batch, result)
  }
  async readLifecycleBatch(batch: LifecycleBatch, signal: AbortSignal) {
    const path = '/api/v2' + targetPath(batch.target) + '/batches/' + encodeURIComponent(batch.batchId)
    const result = await request<Schema<'BatchResult'>>(path, undefined, 'GET', signal, false)
    return batchResults(batch, result)
  }
  async readMessageTime(ref: SessionRef, archived: boolean, signal: AbortSignal): Promise<SessionTimes> {
    const path = threadPath(ref)
    const result = await get<Schema<'TargetMessageTime'>>(
      path + '/message-time?' + new URLSearchParams({ archived: String(archived) }),
      signal,
    )
    checkThread(ref, result)
    return { lastMessageAt: result.lastMessageAt ?? null, lastInputAt: result.lastInputAt ?? null }
  }
  async readTranscript(ref: SessionRef, query: TranscriptQuery, signal: AbortSignal): Promise<HistoryPage> {
    const path = threadPath(ref)
    const params = new URLSearchParams({
      archived: String(query.archived),
      ...(query.cursor ? { cursor: query.cursor } : {}),
    })
    const url = '/api/v2' + path + '/transcript?' + params
    const page = query.singleAttempt
      ? await request<Schema<'TargetTranscript'>>(url, undefined, 'GET', signal, false)
      : await getWhenAvailable<Schema<'TargetTranscript'>>(url, signal, query.onBusy)
    checkThread(ref, page)
    return normalizeHistoryPage(page)
  }
  async readActivity(
    ref: SessionRef,
    turnId: string,
    query: { archived: boolean; cursor?: string },
    signal: AbortSignal,
  ) {
    const path = threadPath(ref)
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
    query: { archived: boolean; field: ContentField; offset: number },
    signal: AbortSignal,
  ) {
    const path = threadPath(ref)
    const params = new URLSearchParams({
      turnId,
      archived: String(query.archived),
      ...(query.field === 'images' ? { images: 'true' } : { field: query.field }),
      offset: String(query.offset),
    })
    const read = query.field === 'images' ? getWorkspace : get
    const page = await read<Schema<'ItemContentResponse'>>(
      path + '/items/' + encodeURIComponent(itemId) + '?' + params,
      signal,
    )
    await this.readPendingIndex(ref, signal)
    return normalizeItemContent(page)
  }
  async readInteractions(ref: SessionRef, signal: AbortSignal): Promise<InteractionSnapshot> {
    // Keep the two target-budgeted reads sequential, but fetch the independent
    // operation journal and environment authorization concurrently.
    const detail = getWhenAvailable<Schema<'InteractionView'>>(
      '/api/v2' + threadPath(ref) + '/interactions',
      signal,
      undefined,
      () => new InteractionUnavailable(),
    ).catch((error) => {
      if (error instanceof ApiError && [403, 404].includes(error.status))
        throw new InteractionDenied(error.message, error.status)
      throw error
    })
    const read = async () => {
      const result = await detail
      checkThread(ref, result, '交互请求归属已变化。')
      await this.readThreadControl(ref, signal)
      return result
    }
    // A journal failure cannot mask an unavailable detail. Authorization
    // denials still take effect immediately, regardless of the other reads.
    const afterDetail = async (error: unknown): Promise<never> => {
      if (!(error instanceof ApiError && [401, 403, 404].includes(error.status))) await detail
      throw error
    }
    const [result, operations, environments] = await Promise.all([
      read(),
      this.readThreadOperations(ref, signal).catch(afterDetail),
      this.listEnvironments(signal).catch(afterDetail),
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
    answer: Answer & { contextVersion: string },
    onId: (id: string) => void,
  ): Promise<CommandRecord> {
    if (!validContextVersion(answer.contextVersion)) throw new Error('请求版本无效，请刷新后核对。')
    const { id, value } = await submitOperation(
      '/api/v2' + threadPath(ref) + '/interactions/' + encodeURIComponent(key) + '/responses',
      ref,
      answer,
      onId,
    )
    return operationRecord(value, id, ref, 'interaction')
  }
  private async readThreadControl(ref: SessionRef, signal: AbortSignal) {
    const value = await getWorkspace<Schema<'ControlView'>>(threadPath(ref) + '/control', signal)
    if (value.targetId !== ref.target || value.epoch !== ref.epoch || value.thread.id !== ref.threadId)
      throw new Error('会话连接已变化。')
    return {
      thread: normalizeThread(value.thread),
      inputVersion: value.inputVersion,
      projectDirectoryVersion: value.projectDirectoryVersion,
      serialMessages: value.serialMessages && !!value.inputVersion,
      attachmentPending: value.attachmentPending,
      quotaRecovery: value.quotaRecovery,
    }
  }
  private async readThreadOperations(ref: SessionRef, signal: AbortSignal) {
    const records = await get<Schema<'OperationList'>>(
      targetPath(ref.target) + '/operations?' + new URLSearchParams({ threadId: ref.threadId }),
      signal,
    )
    return records.items
      .filter((item) => item.targetId === ref.target && item.threadId === ref.threadId)
      .map((item) => operationRecord(item, item.operationId, ref))
  }
  async readProjectDirectory(ref: SessionRef, signal: AbortSignal) {
    const { thread, projectDirectoryVersion } = await this.readThreadControl(ref, signal)
    return { cwd: thread.cwd, version: projectDirectoryVersion }
  }
  async uploadProjectFile(
    ref: SessionRef,
    file: File,
    directoryVersion: string,
    signal: AbortSignal,
    progress: (sent: number) => void,
  ) {
    const base = '/api/v2' + threadPath(ref)
    const query = new URLSearchParams({ connectionEpoch: ref.epoch })
    const receipt = await uploadFile<Schema<'ProjectFileReceipt'>>(
      base + '/project-files?' + query,
      file,
      directoryVersion,
      signal,
      progress,
    )
    if (
      receipt.name !== file.name ||
      receipt.size !== file.size ||
      receipt.projectDirectoryVersion !== directoryVersion
    )
      throw new Error('上传回执不匹配，请核对目标目录。')
    return receipt
  }
  async readCommandControl(ref: SessionRef, signal: AbortSignal): Promise<CommandControl> {
    const [control, operations, environments] = await Promise.all([
      this.readThreadControl(ref, signal),
      this.readThreadOperations(ref, signal),
      this.listEnvironments(signal),
    ])
    const environment = environments.find(
      (env) => env.target === ref.target && env.manageable && env.connection === 'online',
    )
    const permitted = !!environment
    return {
      ...control,
      targetRevision: environment?.configRevision,
      settingsPermitted: permitted,
      approvalPermitted: permitted,
      permitted,
      operations,
    }
  }
  readonly reviewOperation = reviewOperation
  async readCommand(ref: SessionRef, id: string, signal: AbortSignal): Promise<CommandRecord> {
    const result = await readOperation(ref.target, id, signal)
    return operationRecord(result, id, ref)
  }
  async submitCommand(
    ref: SessionRef,
    command: SessionCommand,
    onId: (id: string) => void,
  ): Promise<CommandRecord> {
    const base = '/api/v2' + threadPath(ref)
    const { kind, ...body } = command
    const path = base + (kind === 'message' ? '/messages' : kind === 'interrupt' ? '/interrupt' : '/settings')
    const method = kind === 'settings' || kind === 'permissions' ? 'PATCH' : 'POST'
    const { id, value } = await submitOperation(path, ref, body, onId, method)
    return operationRecord(value, id, ref, kind)
  }
  async readModels(ref: SessionRef, signal: AbortSignal) {
    const result = await get<Schema<'ModelsResponse'>>(threadPath(ref) + '/models', signal)
    await this.readPendingIndex(ref, signal)
    return result
  }
  async readProfiles(ref: SessionRef, signal: AbortSignal) {
    const result = await get<Schema<'PermissionProfilesResponse'>>(
      threadPath(ref) + '/permission-profiles',
      signal,
    )
    await this.readPendingIndex(ref, signal)
    return result
  }
  async readLimits(scope: EnvironmentScope, signal: AbortSignal) {
    // Keep H064 within one transmission retry. A read-slot 429 also ends this refresh.
    const result = await request<Schema<'LimitsResponse'>>(
      '/api/v2' + targetPath(scope.target) + '/limits',
      undefined,
      'GET',
      signal,
      'quota',
    )
    await this.readPendingIndex(scope, signal)
    return result
  }
  async readPendingIndex(scope: EnvironmentScope, signal: AbortSignal, onBusy?: () => void) {
    const response = await getWorkspace<Schema<'PendingIndex'>>(
      targetPath(scope.target) + '/pending',
      signal,
      onBusy,
    )
    if (response.targetId !== scope.target || response.epoch !== scope.epoch)
      throw new ApiError('会话连接已变化。', 409)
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
