import { normalizeTagPreferences, type TagData } from './sessionTags'
const legacyKey = 'codex-rc.ui.v1'
const legacyScope = 'codex-rc.pref-scope.v1'
const devicePrefix = (device: string) => 'codex-rc.ui.v2:' + JSON.stringify(device) + ':'
export const preferencesKey = (device: string, account: string, verified: boolean) =>
  devicePrefix(device) + JSON.stringify([verified ? 'account' : 'epoch', account])

export function migratePreferences(key: string, scope: string) {
  try {
    if (localStorage.getItem(legacyScope) !== scope) return
    const previous = localStorage.getItem(legacyKey)
    if (previous && !localStorage.getItem(key)) savePreferences(loadPreferences(legacyKey), key)
    localStorage.removeItem(legacyKey)
    localStorage.removeItem(legacyScope)
  } catch {
    // Browser storage is optional.
  }
}

export function clearDevicePreferences(device: string) {
  try {
    for (const key of Object.keys(localStorage))
      if (key.startsWith(devicePrefix(device))) localStorage.removeItem(key)
  } catch {
    // In-memory data is cleared separately.
  }
}
export interface Preferences extends TagData {
  pins: string[]
  manualOrder: string[]
  seen: Record<string, string | null>
  hidden: string[]
  collapsed: string[]
}
const stringList = (value: unknown, max: number): string[] =>
  Array.isArray(value)
    ? [...new Set(value.filter((x): x is string => typeof x === 'string' && x.length <= 128))].slice(0, max)
    : []
export function emptyPreferences(): Preferences {
  return {
    pins: [],
    manualOrder: [],
    seen: Object.create(null),
    hidden: [],
    tags: [],
    tagAssignments: Object.create(null),
    collapsed: [],
  }
}

export function loadPreferences(key: string): Preferences {
  try {
    const data = JSON.parse(localStorage.getItem(key) || '{}')
    const prefs = emptyPreferences()
    prefs.pins = stringList(data.pins, 100)
    prefs.manualOrder = stringList(data.manualOrder, 2000)
    Object.assign(prefs, normalizeTagPreferences(data))
    prefs.collapsed = stringList(data.collapsed, 2000).filter((id) => /^cwd:[0-9a-f]{16}$/.test(id))
    if (data.seen && typeof data.seen === 'object') {
      for (const [key, value] of Object.entries(data.seen).slice(-2000)) {
        if (
          key.length <= 128 &&
          (value === null || (typeof value === 'string' && /^[a-f0-9]{24}$/.test(value)))
        )
          prefs.seen[key] = value
      }
    }
    return prefs
  } catch {
    return emptyPreferences()
  }
}

export function savePreferences(prefs: Preferences, key: string): void {
  // Store only UI organization, opaque thread identifiers and message digests — never the access key, transcript, or drafts.
  try {
    localStorage.setItem(
      key,
      JSON.stringify({
        pins: prefs.pins.slice(0, 100),
        manualOrder: prefs.manualOrder.slice(0, 2000),
        seen: Object.fromEntries(Object.entries(prefs.seen).slice(-2000)),
        ...normalizeTagPreferences(prefs),
        collapsed: prefs.collapsed.slice(0, 2000),
      }),
    )
  } catch {
    /* private browsing/storage may be unavailable */
  }
}
