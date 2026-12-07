import { isSortMode, type SortMode } from './sessionSorting'
export type StatusField = 'model' | 'git' | 'context' | 'quota' | 'connection'
export type ReadingMode = 'text' | 'summary' | 'manual'
export interface Appearance {
  theme: 'system' | 'light' | 'dark'
  width: number
  statusFields: StatusField[]
  renderAllMessages: boolean
  readingMode: ReadingMode
  railExpanded: boolean
  sessionLayout: 'directory' | 'flat'
  sessionSort: SortMode
  autoInteractionPopup: boolean
}
export const STATUS_FIELDS: StatusField[] = ['model', 'git', 'context', 'quota', 'connection']
const KEY = 'codex-rc.appearance.v1'
const LAYOUT_VERSION = 2
const PALETTE_VERSION = 2
export function defaults(): Appearance {
  return {
    theme: 'dark',
    width: 348,
    statusFields: [...STATUS_FIELDS],
    renderAllMessages: false,
    readingMode: 'text',
    railExpanded: false,
    sessionLayout: 'flat',
    sessionSort: 'recent',
    autoInteractionPopup: true,
  }
}
export function loadAppearance(hasManualOrder = false, key = KEY): Appearance {
  try {
    const data = JSON.parse(localStorage.getItem(key) || '{}')
    return {
      // The previous custom green palette is retired. Apply the reference
      // dark theme once, without changing other saved layout preferences.
      theme:
        data.themePaletteVersion === PALETTE_VERSION && ['system', 'light', 'dark'].includes(data.theme)
          ? data.theme
          : 'dark',
      width: typeof data.width === 'number' ? Math.max(276, Math.min(480, data.width)) : 348,
      statusFields: Array.isArray(data.statusFields)
        ? [...new Set<StatusField>(data.statusFields.filter((x: StatusField) => STATUS_FIELDS.includes(x)))]
        : [...STATUS_FIELDS],
      renderAllMessages: data.renderAllMessages === true,
      readingMode: ['text', 'summary', 'manual'].includes(data.readingMode) ? data.readingMode : 'text',
      railExpanded: data.railExpanded === true,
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
      autoInteractionPopup: data.autoInteractionPopup !== false,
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

// Theme preference stays with the existing scoped appearance store. This only
// applies the resolved palette and matching mobile browser chrome.
export function applyDocumentTheme(theme: 'light' | 'dark') {
  const root = document.documentElement
  root.dataset.theme = theme
  // Keep the browser tint and exposed page background on the same palette.
  // The browser chrome remains independent from the navigation rail surface.
  const chrome =
    getComputedStyle(root).getPropertyValue('--browser-chrome').trim() ||
    (theme === 'light' ? '#f5fbff' : '#030a11')
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', chrome)
  document.querySelector('meta[name="color-scheme"]')?.setAttribute('content', theme)
}
