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
