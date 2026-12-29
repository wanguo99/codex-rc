import { request } from '../http/client'
import type { ApiSchema as Schema } from './schema'
import type { EnvironmentScope } from '../../domain/scope'
import type { Organization, PreferenceSnapshot, SessionOrder } from '../../domain/preferences'
import { getWorkspace, targetPath } from './requests'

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

export async function readPreferences(scope: EnvironmentScope, signal: AbortSignal) {
  return preferenceSnapshot(
    await getWorkspace<Schema<'PreferenceView'>>(targetPath(scope.target) + '/preferences', signal),
  )
}

export async function writePreferences(current: PreferenceSnapshot, data: Organization) {
  if (!current.writable || !current.scope) throw new Error('偏好暂不可写入。')
  return preferenceSnapshot(
    await request<Schema<'PreferenceView'>>(
      '/api/v2' + targetPath(current.target) + '/preferences',
      { connectionEpoch: current.epoch, scope: current.scope, revision: current.revision, data },
      'PATCH',
    ),
  )
}

export async function writeSessionOrder(pinned: boolean, order: SessionOrder) {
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
