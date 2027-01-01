import { deviceLifetime, request } from '../http/client'
import { ApiError, definitelyNotSent } from '../../shared/requestFailure'
import type { ApiSchema } from './schema'
import {
  CHAT_BUTTONS,
  SESSION_ACTIONS,
  STATUS_FIELDS,
  sharedSettings,
  isChoiceList,
  type PersonalSettings,
} from '../../domain/appearance'
import type { AppearancePort, PersonalSnapshot } from '../../ports/appearance'

const endpoint = '/api/v2/appearance'
type View = ApiSchema<'AppearanceView'>

// Older readers can omit a preference. A successful write must acknowledge all
// five layout fields, including empty lists, with a new revision.
function snapshot(view: View, sent?: ApiSchema<'AppearanceChange'>): PersonalSnapshot {
  const { revision, settings } = view
  if (
    !Number.isSafeInteger(revision) ||
    revision < 0 ||
    (sent && (revision !== sent.revision + 1 || !settings))
  )
    throw new Error()
  if (settings !== null) {
    if (typeof settings !== 'object' || Array.isArray(settings)) throw new Error()
    if (
      (settings.mutedSessions !== undefined &&
        (!Array.isArray(settings.mutedSessions) ||
          settings.mutedSessions.some(
            (s) => typeof s?.target !== 'string' || typeof s.threadId !== 'string',
          ))) ||
      (settings.statusFields !== undefined && !isChoiceList(settings.statusFields, STATUS_FIELDS)) ||
      (settings.notifications !== undefined &&
        !isChoiceList(settings.notifications, ['approval', 'question', 'complete', 'failure']))
    )
      throw new Error()
    const valid = (key: keyof PersonalSettings, allowed: () => boolean) =>
      (settings[key] === undefined && !sent) ||
      (allowed() && (!sent || JSON.stringify(settings[key]) === JSON.stringify(sent.settings[key])))
    if (
      !valid('sessionMenuActions', () => isChoiceList(settings.sessionMenuActions, SESSION_ACTIONS)) ||
      !valid('sessionMenuOrder', () => isChoiceList(settings.sessionMenuOrder, SESSION_ACTIONS, true)) ||
      !valid('chatButtons', () => isChoiceList(settings.chatButtons, CHAT_BUTTONS)) ||
      !valid('chatSwipeLeft', () => ['plan', 'menu'].includes(settings.chatSwipeLeft)) ||
      !valid('planStageOrder', () => ['forward', 'reverse', 'unfinished'].includes(settings.planStageOrder))
    )
      throw new Error()
  }
  return { revision, settings: settings && sharedSettings(settings) }
}

export const appearancePort: AppearancePort = {
  deviceLifetime,
  async read(signal, once) {
    const lifetime = once ? signal : AbortSignal.any([signal, AbortSignal.timeout(45000)])
    return snapshot(await request<View>(endpoint, undefined, 'GET', lifetime, !once))
  },
  async save(revision, settings) {
    const body: ApiSchema<'AppearanceChange'> = { revision, settings }
    return snapshot(await request<View>(endpoint, body, 'PUT'), body)
  },
  failure(error) {
    return error instanceof ApiError
      ? {
          conflict: error.status === 409,
          retryAfterMs: error.retryAfterMs,
          skipRead: definitelyNotSent(error) || error.status === 401 || error.status === 403 || error.stub,
        }
      : {}
  },
}
