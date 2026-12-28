import type { SessionRef } from '../domain/scope'
import type { HistoryPage, SessionDetails, TaskSection } from '../domain/session'
export interface TaskReadPort {
  readChildTranscript(
    ref: SessionRef,
    child: string,
    cursor: string | null,
    signal: AbortSignal,
  ): Promise<HistoryPage>
  readSessionDetails(ref: SessionRef, signal: AbortSignal, section?: TaskSection): Promise<SessionDetails>
}
