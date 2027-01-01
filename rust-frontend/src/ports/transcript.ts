import type { SessionRef } from '../domain/scope'
import type {
  ActivityPage,
  ContentField,
  HistoryPage,
  HistorySearchPage,
  ItemContentPage,
} from '../domain/session'
import type { TaskReadPort } from './tasks'

export type TranscriptQuery = {
  archived: boolean
  cursor?: string
  singleAttempt?: boolean
  onBusy?: () => void
}

export interface TranscriptPort {
  readTranscript(ref: SessionRef, query: TranscriptQuery, signal: AbortSignal): Promise<HistoryPage>
  searchHistory(
    ref: SessionRef,
    query: { text: string; cursor: string | null; archived: boolean; keywords?: boolean },
    signal: AbortSignal,
  ): Promise<HistorySearchPage>
  readActivity(
    ref: SessionRef,
    turnId: string,
    query: { archived: boolean; cursor?: string },
    signal: AbortSignal,
  ): Promise<ActivityPage>
  readItemContent(
    ref: SessionRef,
    turnId: string,
    itemId: string,
    query: { archived: boolean; field: ContentField; offset: number },
    signal: AbortSignal,
  ): Promise<ItemContentPage>
}

export type InspectionPort = Omit<TranscriptPort, 'readTranscript'> & Pick<TaskReadPort, 'readSessionDetails'>
