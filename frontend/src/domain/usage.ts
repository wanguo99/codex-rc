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
  isDefault?: boolean | null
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
export type ModelChoice = { model: string; effort?: string }
export type SettingsCommand =
  | ({ kind: 'settings'; serviceTier?: string | null } & ModelChoice)
  | {
      kind: 'settings'
      collaborationMode: 'default' | 'plan'
      expectedModeRevision: string
      expectedProposalRevision?: string
    }
  | { kind: 'permissions'; permissions: string }

// Keep the percentage and reset summaries in the same provider-window order.
export function quotaPercentSummary(limits: Limits | null) {
  const windows = limits?.available ? (limits.items[0]?.windows ?? []) : []
  return windows.map((w) => Math.max(0, Math.min(100, 100 - w.usedPercent)) + '%').join(' · ') || '—'
}

const pad = (n: number) => String(n).padStart(2, '0')

function quotaDate(seconds?: number | null) {
  const date = typeof seconds === 'number' && seconds > 0 ? new Date(seconds * 1000) : null
  return date && Number.isFinite(date.getTime()) ? date : null
}

export function quotaTimestamp(seconds?: number | null, timeOnly = false) {
  const date = quotaDate(seconds)
  if (!date) return '未知'
  const time = pad(date.getHours()) + ':' + pad(date.getMinutes()) + ':' + pad(date.getSeconds())
  return timeOnly
    ? time
    : date.getFullYear() + '/' + pad(date.getMonth() + 1) + '/' + pad(date.getDate()) + ' ' + time
}

function countdown(ms: number) {
  if (ms <= 0) return '待更新'
  const minutes = Math.floor(ms / 60000)
  const hours = Math.floor(minutes / 60)
  if (hours >= 24) return '剩余' + Math.floor(hours / 24) + 'd ' + pad(hours % 24) + 'h'
  if (hours) return '剩余' + hours + 'h ' + pad(minutes % 60) + 'm'
  return minutes ? '剩余' + minutes + 'm' : '剩余<1m'
}

// The status bar summarizes the same first quota group as the percentage.
// Provider timestamps are Unix seconds; display in the browser's timezone.
export function quotaResetSummary(
  limits: Limits | null,
  now = new Date(),
  mode: 'resetTime' | 'resetCountdown' | 'both' = 'both',
) {
  const windows = limits?.available ? (limits.items[0]?.windows ?? []) : []
  const result = windows.map((window) => {
    const minutes = window.durationMinutes
    const label =
      typeof minutes === 'number' && Number.isFinite(minutes) && minutes > 0
        ? minutes % 1440 === 0
          ? minutes / 1440 + 'd'
          : minutes % 60 === 0
            ? minutes / 60 + 'h'
            : minutes + 'm'
        : window.kind === 'primary'
          ? '主'
          : '次'
    const date = quotaDate(window.resetsAt)
    if (!date) {
      return { compact: label + ' —', detail: label + ' 未知' }
    }
    const year = date.getFullYear()
    const monthDay =
      pad(date.getMonth() + 1) + '/' + pad(date.getDate()) + ' (周' + '日一二三四五六'[date.getDay()] + ')'
    const time = pad(date.getHours()) + ':' + pad(date.getMinutes())
    const today =
      year === now.getFullYear() && date.getMonth() === now.getMonth() && date.getDate() === now.getDate()
    const prefix =
      today && (minutes ?? 0) < 1440 ? '' : (year !== now.getFullYear() ? year + '/' : '') + monthDay + ' '
    const left = countdown(date.getTime() - now.getTime())
    return {
      compact:
        label +
        ' ' +
        (mode === 'resetCountdown' ? left : prefix + time + (mode === 'both' ? '（' + left + '）' : '')),
      detail: label + ' ' + year + '/' + monthDay + ' ' + time,
    }
  })
  return {
    compact: result.map((entry) => entry.compact).join(' · ') || '—',
    detail: result.map((entry) => entry.detail).join(' · ') || '未知',
  }
}

export type QuotaRecovery = 'waiting' | 'ready' | 'unavailable' | null

// Only the selected thread's control response can authorize this hint. A
// provider-wide quota percentage cannot establish recovery or account mode.
export function quotaRecoveryMessage(status: QuotaRecovery | undefined, canSend: boolean) {
  if (status === 'waiting') return '当前额度已用完，发送新消息可能仍会失败。'
  if (status === 'unavailable') return '暂时无法核对额度。'
  return status === 'ready' && canSend ? '额度已恢复，发送新消息可继续此会话。' : ''
}
