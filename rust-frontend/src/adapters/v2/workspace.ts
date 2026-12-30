import type { ApiSchema as Schema } from './schema'
import { readPendingIndex } from './interactions'
import { updatesPort } from './updates'
import { notificationPort } from './notifications'
import { appearancePort } from './appearance'
import { readingPort } from './reading'
import { recoveryPort } from '../http/recovery'
import { parseVersions, subscribeEvents } from '../events'
import type { WorkspaceAdapter } from '../../ports/workspace'
import type { WorkspaceEvent } from '../../ports/realtime'
import type { EnvironmentScope, IdentityContext } from '../../domain/scope'
import { get, targetPath } from './requests'
import { reviewOperation, readOperationHistory } from './operations'
import { readPreferences, writePreferences, writeSessionOrder } from './preferences'
import {
  scanCatalog,
  readActiveCatalog,
  readTargetCatalog,
  readCatalogPage,
  readMessageTime,
} from './catalog'
import {
  readLifecyclePermissions,
  readResumeEndpoint,
  readDeleteDiagnostics,
  readLifecycleOperations,
  readLifecycleOperation,
  submitLifecycle,
  submitLifecycleBatch,
  readLifecycleBatch,
} from './lifecycle'
import { readCreationModels, readDirectories, createDirectory, browseDirectories } from './directories'
import { searchHistory, readTranscript, readActivity, readItemContent } from './transcript'
import { readChildTranscript, readSessionDetails } from './tasks'
import {
  changeGoal,
  readCollaboration,
  readInteractionPreview,
  readInteractions,
  submitInteraction,
  readProjectDirectory,
  uploadProjectFile,
  readCommandControl,
  readCommand,
  submitCommand,
} from './commands'
import { readModels, readProfiles, readLimits } from './usage'

export class ApiV2Adapter implements WorkspaceAdapter {
  readonly recovery = recoveryPort
  readonly appearance = appearancePort
  readonly reading = readingPort
  readonly notifications = notificationPort
  readonly updates = updatesPort
  readonly lifecycleBatchLimit = 20
  async listEnvironments(signal: AbortSignal) {
    const result = await get<Schema<'TargetList'>>('/targets', signal)
    return result.items.map((target) => ({
      target: target.id,
      label: target.label,
      configRevision: target.configRevision,
      manageable: target.manageable ?? false,
      terminalRestricted: target.terminalRestricted,
      connection: target.connectionState ?? ('unknown' as const),
    }))
  }
  readPendingIndex(scope: EnvironmentScope, signal: AbortSignal, onBusy?: () => void) {
    return readPendingIndex(targetPath(scope.target), scope, signal, onBusy)
  }
  subscribe(identity: IdentityContext, listener: (event: WorkspaceEvent) => void) {
    return subscribeEvents(
      '/api/v2/events',
      ['codex-rc-v2', 'device.' + identity.deviceId],
      (value) => {
        if (!value || typeof value !== 'object') return null
        const event = value as Record<string, unknown>
        return event.type === 'targets.changed' &&
          (event.schemaVersion === undefined || event.schemaVersion === 2)
          ? parseVersions(event.targets)
          : null
      },
      listener,
    )
  }
  readonly reviewOperation = reviewOperation
  readPreferences = readPreferences
  writePreferences = writePreferences
  writeSessionOrder = writeSessionOrder
  scanCatalog = scanCatalog
  readActiveCatalog = readActiveCatalog
  readTargetCatalog = readTargetCatalog
  readCatalogPage = readCatalogPage
  readMessageTime = readMessageTime
  readLifecyclePermissions = readLifecyclePermissions
  readResumeEndpoint = readResumeEndpoint
  readDeleteDiagnostics = readDeleteDiagnostics
  readLifecycleOperations = readLifecycleOperations
  readLifecycleOperation = readLifecycleOperation
  submitLifecycle = submitLifecycle
  submitLifecycleBatch = submitLifecycleBatch
  readLifecycleBatch = readLifecycleBatch
  readCreationModels = readCreationModels
  readDirectories = readDirectories
  createDirectory = createDirectory
  browseDirectories = browseDirectories
  readOperationHistory = readOperationHistory
  searchHistory = searchHistory
  readTranscript = readTranscript
  readActivity = readActivity
  readItemContent = readItemContent
  readChildTranscript = readChildTranscript
  readSessionDetails = readSessionDetails
  changeGoal = changeGoal
  readCollaboration = readCollaboration
  readInteractionPreview = readInteractionPreview
  readInteractions = readInteractions
  submitInteraction = submitInteraction
  readProjectDirectory = readProjectDirectory
  uploadProjectFile = uploadProjectFile
  readCommandControl = readCommandControl
  readCommand = readCommand
  submitCommand = submitCommand
  readModels = readModels
  readProfiles = readProfiles
  readLimits = readLimits
}
