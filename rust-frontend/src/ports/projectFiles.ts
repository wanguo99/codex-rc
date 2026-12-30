import type { SessionRef } from '../domain/scope'

export interface ProjectFilePort {
  readProjectDirectory(ref: SessionRef, signal: AbortSignal): Promise<string>
  uploadProjectFile(
    ref: SessionRef,
    file: File,
    signal: AbortSignal,
    progress: (sent: number) => void,
  ): Promise<{ name: string; size: number }>
}
