import type { TerminalPort } from '../../ports/terminal'
import { terminalSocket, prepareTerminal } from './socket'

export const terminalPort: TerminalPort = {
  prepare: prepareTerminal,
  // No inspection transport is needed to display an existing summary.
  inspect: async (...args) => (await import('./inspect')).inspectTerminal(...args),
  connect: terminalSocket,
}
