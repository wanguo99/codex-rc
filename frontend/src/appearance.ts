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
  railPinned: boolean
  statusFields: StatusField[]
  renderAllMessages: boolean
  sessionLayout: 'directory' | 'flat'
  sessionSort: SortMode
  autoInteractionPopup: boolean
  popupExceptions: SessionScope[]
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
const LAYOUT_VERSION = 2
const PALETTE_VERSION = 2
export function defaults(): Appearance {
  return {
    theme: PUBLIC_THEME,
    width: LIST_WIDTH.default,
    chatWidth: CHAT_WIDTH.default,
    railPinned: false,
    statusFields: [...STATUS_FIELDS],
    renderAllMessages: false,
    sessionLayout: 'flat',
    sessionSort: 'recent',
    autoInteractionPopup: true,
    popupExceptions: [],
    mutedSessions: [],
    pushFollowsPopup: false,
    syncReading: true,
    confirmSystemPaste: true,
    notifications: ['approval', 'question', 'complete', 'failure'],
    terminalPasteEnter: true,
  }
}
function layoutPreference(value: unknown, range: typeof LIST_WIDTH): number {
  return typeof value === 'number' && Number.isFinite(value)
    ? Math.max(range.min, Math.min(range.max, Math.round(value)))
    : range.default
}
export function loadAppearance(hasManualOrder = false, key = KEY): Appearance {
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
      railPinned: data.railPinned === true,
      statusFields: Array.isArray(data.statusFields)
        ? [...new Set<StatusField>(data.statusFields.filter((x: StatusField) => STATUS_FIELDS.includes(x)))]
        : [...STATUS_FIELDS],
      renderAllMessages: data.renderAllMessages === true,
      // The previous release saved the directory default even without a user choice.
      // Migrate those legacy values once; subsequent explicit choices persist.
      sessionLayout:
        data.sessionLayoutVersion === LAYOUT_VERSION && data.sessionLayout === 'directory'
          ? 'directory'
          : 'flat',
      sessionSort:
        data.sessionSortVersion !== 2 && hasManualOrder
          ? 'manual'
          : isSortMode(data.sessionSort)
            ? data.sessionSort
            : 'recent',
      popupExceptions: oldMutes ? [] : readSessions(data.popupExceptions),
      mutedSessions: readSessions(oldMutes ? data.popupExceptions : data.mutedSessions),
      pushFollowsPopup: data.pushFollowsPopup === true,
      autoInteractionPopup: data.autoInteractionPopup !== false,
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
        sessionLayoutVersion: LAYOUT_VERSION,
        sessionSortVersion: 2,
        themePaletteVersion: PALETTE_VERSION,
      }),
    )
  } catch {
    /* storage unavailable */
  }
}
