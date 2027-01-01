import type { SessionRef } from '../domain/scope'

export type ReadingMark = {
  turn: string
  item: string
  width: number
  block: number
  fraction: number
  offset: number
  pages: number
}
export type ReadingTarget = { session: SessionRef; archived: boolean; account: string }
export type ReadingSnapshot = { revision: number; mark: ReadingMark | null }
export interface ReadingPort {
  deviceLifetime(): AbortSignal
  changeId(): string
  read(target: ReadingTarget, signal: AbortSignal): Promise<ReadingSnapshot>
  save(target: ReadingTarget, snapshot: ReadingSnapshot): Promise<number>
  failure(error: unknown): 'conflict' | 'disabled' | 'rejected' | 'undispatched' | undefined
}
