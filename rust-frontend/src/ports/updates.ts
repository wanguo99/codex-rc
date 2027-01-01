export interface UpdatePreferences {
  channel: 'stable' | 'preview'
  period: 'daily' | 'weekly' | 'monthly' | 'off'
  strategy: 'notify' | 'ignore' | 'auto'
  revision: string | null
  confirmAutomatic: boolean
}

export type UpdateCommand = {
  operationId: string
  action: 'check' | 'configure' | 'install'
  settings?: UpdatePreferences
  target?: string | null
}

export interface UpdateStatus extends Omit<UpdatePreferences, 'confirmAutomatic' | 'revision'> {
  revision?: string | null
  source: 'github' | 'local'
  managed: boolean
  configurable: boolean
  installable: boolean
  state:
    | 'idle'
    | 'queued'
    | 'checking'
    | 'downloading'
    | 'verifying'
    | 'switching'
    | 'completed'
    | 'failed'
    | 'rolledBack'
    | 'interrupted'
  operationId: string | null
  checkedAt: number | null
  currentCommit: string | null
  latest: string | null
  error: string | null
  localAvailable: boolean
  localCommit?: string | null
  downloadedBytes?: number | null
  totalBytes?: number | null
  installPhase?: 'queued' | 'downloading' | 'verifying' | 'installing' | 'restarting' | null
}

export interface UpdatePort {
  deviceLifetime(): AbortSignal
  exchange(command: UpdateCommand | undefined, signal: AbortSignal): Promise<UpdateStatus>
  failure(error: unknown): 'rejected' | 'unknown'
  readReceipt(): string
  writeReceipt(id: string): void
}
