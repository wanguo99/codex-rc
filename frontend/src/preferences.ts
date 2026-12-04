import { normalizeTagPreferences, type TagData } from './sessionTags'
const KEY = 'codex-rc.ui.v1'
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
function empty(): Preferences {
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

export function loadPreferences(): Preferences {
  try {
    const data = JSON.parse(localStorage.getItem(KEY) || '{}')
    const prefs = empty()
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
    return empty()
  }
}

export function savePreferences(prefs: Preferences): void {
  // Store only UI organization, opaque thread identifiers and message digests — never the access key, transcript, or drafts.
  try {
    localStorage.setItem(
      KEY,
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
