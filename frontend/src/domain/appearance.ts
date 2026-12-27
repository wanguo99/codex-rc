export type ResolvedTheme = 'light' | 'dark'
export type ThemePreference = ResolvedTheme | 'system'

export type SessionScope = { target: string; threadId: string }
export const matchesSession =
  ({ target, threadId }: SessionScope) =>
  (item: SessionScope) =>
    item.target === target && item.threadId === threadId

export const SESSION_ACTIONS = [
  'pin',
  'rename',
  'mute',
  'copyId',
  'search',
  'details',
  'plan',
  'goal',
  'children',
  'copyResume',
  'unarchive',
  'delete',
] as const
export type SessionAction = (typeof SESSION_ACTIONS)[number]
export type SessionMenuKey = 'sessionMenuActions' | 'sessionMenuOrder'
export const DEFAULT_SESSION_ACTIONS: SessionAction[] = ['plan', 'goal', 'children', 'copyResume']

export type PlanStageOrder = 'reverse' | 'forward' | 'unfinished'
export type StageSort = { value: PlanStageOrder; change?: (order: PlanStageOrder) => Promise<void> }
export const CHAT_BUTTONS = ['plan', 'terminal', 'planMode'] as const
export type StatusField =
  | 'model'
  | 'effort'
  | 'permission'
  | 'resetTime'
  | 'resetCountdown'
  | 'git'
  | 'context'
  | 'quota'
  | 'connection'
export interface PersonalSettings {
  theme: ThemePreference
  chatWidth: number
  chatSwipeLeft: 'plan' | 'menu'
  chatButtons: (typeof CHAT_BUTTONS)[number][]
  statusFields: StatusField[]
  sessionMenuActions: SessionAction[]
  sessionMenuOrder: SessionAction[]
  renderAllMessages: boolean
  autoInteractionPopup: boolean
  planStageOrder: PlanStageOrder
  mutedSessions: SessionScope[]
  pushFollowsPopup: boolean
  syncReading: boolean
  confirmSystemPaste: boolean
  notifications: ('approval' | 'question' | 'complete' | 'failure')[]
  terminalPasteEnter: boolean
}
export const STATUS_FIELDS: StatusField[] = [
  'model',
  'effort',
  'git',
  'context',
  'quota',
  'connection',
  'permission',
  'resetTime',
  'resetCountdown',
]
export const LIST_WIDTH = { min: 240, max: 480, default: 348 }
export const CHAT_WIDTH = { min: 50, max: 100, default: 90 }
// Only these preferences belong in the shared account snapshot.
export function personalDefaults(): PersonalSettings {
  return {
    theme: 'dark',
    chatWidth: CHAT_WIDTH.default,
    chatSwipeLeft: 'plan',
    chatButtons: [...CHAT_BUTTONS],
    statusFields: [...STATUS_FIELDS],
    sessionMenuActions: [...DEFAULT_SESSION_ACTIONS],
    sessionMenuOrder: [...SESSION_ACTIONS],
    renderAllMessages: false,
    autoInteractionPopup: true,
    planStageOrder: 'reverse',
    mutedSessions: [],
    pushFollowsPopup: false,
    syncReading: true,
    confirmSystemPaste: true,
    notifications: ['approval', 'question', 'complete', 'failure'],
    terminalPasteEnter: true,
  }
}

const sharedKeys = Object.keys(personalDefaults()) as (keyof PersonalSettings)[]
// Only account fields cross the port. A legacy partial read must not erase
// a newer field on this device or overwrite device-only geometry.
export function sharedSettings(value: PersonalSettings): PersonalSettings
export function sharedSettings(value: Partial<PersonalSettings>): Partial<PersonalSettings>
export function sharedSettings(value: Partial<PersonalSettings>): Partial<PersonalSettings> {
  return Object.fromEntries(
    sharedKeys.filter((key) => Object.hasOwn(value, key)).map((key) => [key, value[key]]),
  )
}

export function isChoiceList(value: unknown, choices: readonly string[], full = false) {
  return (
    Array.isArray(value) &&
    (!full || value.length === choices.length) &&
    value.every((key) => choices.includes(key)) &&
    new Set(value).size === value.length
  )
}
