const KEY = 'codex-rc.ui.v1'
export const UNGROUPED = 'ungrouped'
export interface Group {
  id: string
  label: string
}
export interface Preferences {
  pins: string[]
  manualOrder: string[]
  seen: Record<string, string | null>
  hidden: string[]
  groups: Group[]
  assignments: Record<string, string>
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
    groups: [],
    assignments: Object.create(null),
    collapsed: [],
  }
}

export function loadPreferences(): Preferences {
  try {
    const data = JSON.parse(localStorage.getItem(KEY) || '{}')
    const prefs = empty()
    prefs.pins = stringList(data.pins, 100)
    prefs.manualOrder = stringList(data.manualOrder, 2000)
    prefs.hidden = stringList(data.hidden, 1000)
    prefs.collapsed = stringList(data.collapsed, 100)
    if (Array.isArray(data.groups)) {
      const ids = new Set([UNGROUPED])
      for (const group of data.groups) {
        if (
          group &&
          typeof group.id === 'string' &&
          group.id.length <= 128 &&
          !ids.has(group.id) &&
          typeof group.label === 'string' &&
          group.label.trim() &&
          prefs.groups.length < 50
        ) {
          prefs.groups.push({ id: group.id, label: group.label.trim().slice(0, 32) })
          ids.add(group.id)
        }
      }
    }
    const groupIds = new Set(prefs.groups.map((g) => g.id))
    if (data.assignments && typeof data.assignments === 'object') {
      for (const [key, value] of Object.entries(data.assignments).slice(-2000)) {
        if (key.length <= 128 && typeof value === 'string' && groupIds.has(value))
          prefs.assignments[key] = value
      }
    }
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
        hidden: prefs.hidden.slice(0, 1000),
        groups: prefs.groups.slice(0, 50),
        assignments: Object.fromEntries(Object.entries(prefs.assignments).slice(-2000)),
        collapsed: prefs.collapsed.slice(0, 100),
      }),
    )
  } catch {
    /* private browsing/storage may be unavailable */
  }
}
