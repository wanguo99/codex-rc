import type { TaskReadPort } from './tasks'
import type { CommandPort, OperationHistoryPort } from './commands'
import type { PendingIndexPort } from './interactions'
import type { EnvironmentPort } from './environment'
import type { UpdatePort } from './updates'
import type { NotificationPort } from './notifications'
import type { AppearancePort } from './appearance'
import type { ReadingPort } from './reading'
import type { RecoveryPort } from './recovery'
import type { RealtimePort } from './realtime'
import type { ModelCatalogPort } from './models'
import type { UsageReadPort } from './usage'
import type { PreferencePort } from '../domain/preferences'
import type { CatalogPort } from './catalog'
import type { TranscriptPort } from './transcript'
import type { LifecyclePort } from './lifecycle'

/** Only the application assembly needs the full set of workspace ports. */
export interface WorkspaceAdapter
  extends
    EnvironmentPort,
    RealtimePort,
    PendingIndexPort,
    CommandPort,
    OperationHistoryPort,
    TaskReadPort,
    ModelCatalogPort,
    UsageReadPort,
    CatalogPort,
    TranscriptPort,
    PreferencePort,
    LifecyclePort {
  readonly recovery: RecoveryPort
  readonly appearance: AppearancePort
  readonly reading: ReadingPort
  readonly notifications: NotificationPort
  readonly updates: UpdatePort
}
