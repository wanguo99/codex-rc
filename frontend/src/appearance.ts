import { isSortMode, type SortMode } from './domain/sessionSorting'
import { isThemePreference, PUBLIC_THEME } from './shared/browser/documentTheme'
import {
  CHAT_BUTTONS,
  CHAT_WIDTH,
  DEFAULT_SESSION_ACTIONS,
  LIST_WIDTH,
  SESSION_ACTIONS,
  STATUS_FIELDS,
  isChoiceList,
  personalDefaults,
  type PersonalSettings,
  type SessionScope,
  type SessionAction,
  type StatusField,
} from './domain/appearance'
export {
  matchesSession,
  CHAT_WIDTH,
  LIST_WIDTH,
  SESSION_ACTIONS,
  STATUS_FIELDS,
  DEFAULT_SESSION_ACTIONS,
  personalDefaults,
  type PlanStageOrder,
  type StageSort,
  type SessionAction,
  type SessionMenuKey,
  type SessionScope,
  type StatusField,
} from './domain/appearance'

export interface Appearance extends PersonalSettings {
  width: number
  railPinned: boolean
  sessionSort: SortMode
}
function readSessions(value: unknown): SessionScope[] {
  return Array.isArray(value)
    ? value.filter((x) => typeof x?.target === 'string' && typeof x.threadId === 'string')
    : []
}

function menuActions(value: unknown, all = false): SessionAction[] {
  return isChoiceList(value, SESSION_ACTIONS, all)
    ? (value as SessionAction[])
    : [...(all ? SESSION_ACTIONS : DEFAULT_SESSION_ACTIONS)]
}

const KEY = 'codex-rc.appearance.v1'
const PALETTE_VERSION = 2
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
