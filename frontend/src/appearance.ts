export type StatusField = 'model' | 'git' | 'context' | 'quota' | 'connection'
export interface Appearance {
  theme: 'system' | 'light' | 'dark'
  width: number
  statusFields: StatusField[]
  renderAllMessages: boolean
}
export const STATUS_FIELDS: StatusField[] = ['model', 'git', 'context', 'quota', 'connection']
const KEY = 'codex-rc.appearance.v1'
export function defaults(): Appearance {
  return { theme: 'system', width: 348, statusFields: [...STATUS_FIELDS], renderAllMessages: false }
}
export function loadAppearance(): Appearance {
  try {
    const data = JSON.parse(localStorage.getItem(KEY) || '{}')
    return {
      theme: ['system', 'light', 'dark'].includes(data.theme) ? data.theme : 'system',
      width: typeof data.width === 'number' ? Math.max(276, Math.min(480, data.width)) : 348,
      statusFields: Array.isArray(data.statusFields)
        ? [...new Set<StatusField>(data.statusFields.filter((x: StatusField) => STATUS_FIELDS.includes(x)))]
        : [...STATUS_FIELDS],
      renderAllMessages: data.renderAllMessages === true,
    }
  } catch {
    return defaults()
  }
}
export function saveAppearance(value: Appearance) {
  try {
    localStorage.setItem(KEY, JSON.stringify(value))
  } catch {
    /* storage unavailable */
  }
}
