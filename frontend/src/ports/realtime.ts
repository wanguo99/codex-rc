import type { IdentityContext, SessionRef, EnvironmentVersions } from '../domain/scope'
import type { LiveTranscript } from '../domain/liveTranscript'

export type ConnectionIssue = 'update' | 'restart' | 'network'
export type WorkspaceEvent =
  | { kind: 'versions'; versions: EnvironmentVersions }
  | { kind: 'mutes'; revision: number }
  | { kind: 'disconnected'; issue: ConnectionIssue }
  | { kind: 'probing' }
  | { kind: 'responsive' }
  | ({ kind: 'transcript' } & LiveTranscript)
export type WorkspaceEvents = {
  close(): void
  selectTranscript(scope: SessionRef | null, activity: boolean, force?: boolean): void
}

export interface RealtimePort {
  subscribe(identity: IdentityContext, listener: (event: WorkspaceEvent) => void): WorkspaceEvents
}
