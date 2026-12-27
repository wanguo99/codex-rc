import { isSortMode, type SortMode } from './sessionSorting'
import { isThemePreference, PUBLIC_THEME, type ThemePreference } from './documentTheme'
export type SessionScope = { target: string; threadId: string }
export const matchesSession =
  ({ target, threadId }: SessionScope) =>
  (item: SessionScope) =>
    item.target === target && item.threadId === threadId

function readSessions(value: unknown): SessionScope[] {
  return Array.isArray(value)
    ? value.filter((x) => typeof x?.target === 'string' && typeof x.threadId === 'string')
    : []
}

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

function menuActions(value: unknown, all = false): SessionAction[] {
  return Array.isArray(value) &&
    (!all || value.length === SESSION_ACTIONS.length) &&
    value.every((item) => SESSION_ACTIONS.includes(item)) &&
    new Set(value).size === value.length
    ? value
    : [...(all ? SESSION_ACTIONS : DEFAULT_SESSION_ACTIONS)]
}

export type PlanStageOrder = 'reverse' | 'forward' | 'unfinished'
export type StageSort = { value: PlanStageOrder; change?: (order: PlanStageOrder) => Promise<void> }
const CHAT_BUTTONS = ['plan', 'terminal', 'planMode'] as const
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
export interface Appearance {
  theme: ThemePreference
  width: number
  chatWidth: number
  chatSwipeLeft: 'plan' | 'menu'
  chatButtons: (typeof CHAT_BUTTONS)[number][]
  railPinned: boolean
  statusFields: StatusField[]
  sessionMenuActions: SessionAction[]
  sessionMenuOrder: SessionAction[]
  renderAllMessages: boolean
  sessionSort: SortMode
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
const KEY = 'codex-rc.appearance.v1'
const PALETTE_VERSION = 2
// Only these preferences belong in the shared account snapshot.
export function personalDefaults(): Omit<Appearance, 'width' | 'railPinned' | 'sessionSort'> {
  return {
    theme: PUBLIC_THEME,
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
export function defaults(): Appearance {
  return { ...personalDefaults(), width: LIST_WIDTH.default, railPinned: false, sessionSort: 'recent' }
}
function layoutPreference(value: unknown, range: typeof LIST_WIDTH): number {
  return typeof value === 'number' && Number.isFinite(value)
    ? Math.max(range.min, Math.min(range.max, Math.round(value)))
    : range.default
}
export function loadAppearance(key = KEY): Appearance {
  try {
    const data = JSON.parse(localStorage.getItem(key) || '{}')
    const oldMutes = data.mutedSessions === undefined && data.autoInteractionPopup !== false
    return {
      // The previous custom green palette is retired. Apply the reference
      // dark theme once, without changing other saved layout preferences.
      theme:
        data.themePaletteVersion === PALETTE_VERSION && isThemePreference(data.theme)
          ? data.theme
          : PUBLIC_THEME,
      width: layoutPreference(data.width, LIST_WIDTH),
      chatWidth: layoutPreference(data.chatWidth, CHAT_WIDTH),
      chatSwipeLeft: data.chatSwipeLeft === 'menu' ? 'menu' : 'plan',
      chatButtons: Array.isArray(data.chatButtons)
        ? CHAT_BUTTONS.filter((key) => data.chatButtons.includes(key))
        : [...CHAT_BUTTONS],
      railPinned: data.railPinned === true,
      sessionMenuActions: menuActions(data.sessionMenuActions),
      sessionMenuOrder: menuActions(data.sessionMenuOrder, true),
      statusFields: Array.isArray(data.statusFields)
        ? [...new Set<StatusField>(data.statusFields.filter((x: StatusField) => STATUS_FIELDS.includes(x)))]
        : [...STATUS_FIELDS],
      renderAllMessages: data.renderAllMessages === true,
      sessionSort: isSortMode(data.sessionSort) ? data.sessionSort : 'recent',
      mutedSessions: readSessions(oldMutes ? data.popupExceptions : data.mutedSessions),
      pushFollowsPopup: data.pushFollowsPopup === true,
      autoInteractionPopup: data.autoInteractionPopup !== false,
      planStageOrder:
        data.planStageOrder === 'forward' || data.planStageOrder === 'unfinished'
          ? data.planStageOrder
          : 'reverse',
      syncReading: data.syncReading !== false,
      confirmSystemPaste: data.confirmSystemPaste !== false,
      notifications: Array.isArray(data.notifications)
        ? defaults().notifications.filter((k) => data.notifications.includes(k))
        : defaults().notifications,
      terminalPasteEnter: data.terminalPasteEnter !== false,
    }
  } catch {
    return defaults()
  }
}
export function saveAppearance(value: Appearance, key = KEY) {
  try {
    localStorage.setItem(
      key,
      JSON.stringify({
        ...value,
        themePaletteVersion: PALETTE_VERSION,
      }),
    )
  } catch {
    /* storage unavailable */
  }
}
