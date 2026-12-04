// Account quota is read-only. Do not expose provider credentials or cache it
// across authenticated workspace instances.
export interface QuotaWindow {
  kind: string
  usedPercent: number
  durationMinutes?: number | null
  resetsAt?: number | null
}
export interface Limits {
  available: boolean
  updatedAt: number
  items: {
    id: string
    label: string
    windows: QuotaWindow[]
  }[]
}

export interface ModelOption {
  model: string
  displayName?: string | null
  defaultReasoningEffort?: string | null
  supportedReasoningEfforts?: { reasoningEffort: string }[] | null
  serviceTiers?: { id: string; name?: string | null }[] | null
}
export interface ModelCatalog {
  available: boolean
  items: ModelOption[]
}
export interface PermissionCatalog {
  current: string | null
  items: { id: string; description?: string | null; allowed: boolean }[]
}
export type SettingsCommand =
  | { kind: 'settings'; model: string; effort?: string; serviceTier?: string | null }
  | { kind: 'permissions'; permissions: string }
