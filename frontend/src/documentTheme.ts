export type ResolvedTheme = 'light' | 'dark'
export type ThemePreference = ResolvedTheme | 'system'

export const PUBLIC_THEME: ResolvedTheme = 'dark'
export const SYSTEM_THEME_QUERY = '(prefers-color-scheme: dark)'
const preferenceKey = 'codexRcThemePreference'

export function isThemePreference(value: unknown): value is ThemePreference {
  return value === 'system' || value === 'light' || value === 'dark'
}

export function resolveTheme(preference: ThemePreference, systemDark: boolean): ResolvedTheme {
  return preference === 'system' ? (systemDark ? 'dark' : 'light') : preference
}

export function applyDocumentTheme(theme: ResolvedTheme) {
  const root = document.documentElement
  root.dataset.theme = theme
  const chrome = getComputedStyle(root).getPropertyValue('--browser-chrome').trim()
  // The synchronous theme stylesheet supplies the same value for the canvas
  // and metadata. Leave the HTML fallback in place if that stylesheet failed.
  if (chrome) document.querySelector('meta[name="theme-color"]')?.setAttribute('content', chrome)
  document.querySelector('meta[name="color-scheme"]')?.setAttribute('content', theme)
}

export function rememberDocumentTheme(preference: ThemePreference | null) {
  try {
    const state = history.state
    if ((state?.[preferenceKey] ?? null) === preference) return
    const next = { ...state }
    if (preference === null) delete next[preferenceKey]
    else next[preferenceKey] = preference
    history.replaceState(next, '')
  } catch {
    // History may be restricted. Theme changes still apply to this document.
  }
}

export function resetDocumentTheme() {
  rememberDocumentTheme(null)
  applyDocumentTheme(PUBLIC_THEME)
}

export function bootstrapDocumentTheme() {
  try {
    const state = history.state
    const preference = state?.[preferenceKey]
    if (!isThemePreference(preference) || state?.codexRcFreshAccountVisit !== false) return
    // Read only this established history entry, never the appearance data of
    // another account. A copied URL alone cannot carry a hint to a new tab.
    const slot = new URLSearchParams(location.search).get('account-slot')
    const established =
      slot === null
        ? state.codexRcLegacyAccountVisit === true
        : /^[0-9a-f]{32}$/.test(slot) && state.codexRcAccountSlot === slot
    if (established) applyDocumentTheme(resolveTheme(preference, matchMedia(SYSTEM_THEME_QUERY).matches))
  } catch {
    // The static shell already supplies the public theme.
  }
}
