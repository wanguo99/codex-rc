export type ResolvedTheme = 'light' | 'dark'
export type ThemePreference = ResolvedTheme | 'system'

export const PUBLIC_THEME: ResolvedTheme = 'dark'
export const SYSTEM_THEME_QUERY = '(prefers-color-scheme: dark)'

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
