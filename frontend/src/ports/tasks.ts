import type { RecoveryPort } from './recovery'
import type { CommandPort } from './commands'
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

export interface TaskPanelPort extends TaskReadPort, Pick<CommandPort, 'readCommandControl' | 'readCommand'> {
  readonly recovery: RecoveryPort
}
