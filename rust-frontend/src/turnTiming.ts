import type { Turn } from './domain/session'

export function formatDuration(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds))
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const remainder = total % 60
  return hours > 0
    ? `${hours}h ${minutes}m ${remainder}s`
    : minutes > 0
      ? `${minutes}m ${remainder}s`
      : `${remainder}s`
}

/** Only native completed-turn metadata, never an estimate from message time. */
export function completedTiming(turn: Pick<Turn, 'status' | 'completedAt' | 'durationMs'>) {
  const { completedAt, durationMs } = turn
  if (
    turn.status !== 'completed' ||
    typeof completedAt !== 'number' ||
    !Number.isFinite(completedAt) ||
    completedAt <= 0 ||
    typeof durationMs !== 'number' ||
    !Number.isFinite(durationMs) ||
    durationMs < 0
  )
    return null
  const date = new Date(completedAt * 1000)
  if (!Number.isFinite(date.getTime())) return null
  return { date, duration: formatDuration(durationMs / 1000) }
}
