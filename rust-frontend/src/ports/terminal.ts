import type { SessionRef } from '../domain/scope'

/** Independent terminal transport. A passive probe never yields an input channel. */
export type TerminalPort = {
  connect(device: string): WebSocket
  prepare(device: string): TerminalHandshake
  inspect(scope: SessionRef, device: string, signal: AbortSignal, current: () => boolean): Promise<unknown>
}
export type TerminalHandshake = {
  take(): WebSocket
  cancel(): void
}
