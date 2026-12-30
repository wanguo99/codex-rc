import type { SessionRef } from '../domain/scope'

export type ProjectDirectory = Readonly<{ cwd: string; version: string }>

export interface ProjectFilePort {
  readProjectDirectory(ref: SessionRef, signal: AbortSignal): Promise<ProjectDirectory | undefined>
  uploadProjectFile(
    ref: SessionRef,
    file: File,
    version: string,
    signal: AbortSignal,
    progress: (sent: number) => void,
  ): Promise<{ name: string; size: number; projectDirectoryVersion: string }>
}
