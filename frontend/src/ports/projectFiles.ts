import type { SessionRef } from '../domain/scope'

export interface ProjectFilePort {
  uploadProjectFile(
    ref: SessionRef,
    file: File,
    signal: AbortSignal,
    progress: (sent: number) => void,
  ): Promise<{ name: string; size: number }>
}
