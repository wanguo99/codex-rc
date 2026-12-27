export interface RecoveryPort {
  observeReads(signal: AbortSignal, lost: () => void, restored: () => void): void
  confirmReadConnection(): void
  hasPendingWrites(): boolean
  readEntry(signal: AbortSignal): Promise<string | undefined>
}
