import type { TerminalPort } from '../../ports/terminal'
import { terminalSocket, prepareTerminal } from './socket'
import { inspectTerminal } from './inspect'

export const terminalPort: TerminalPort = {
  prepare: prepareTerminal,
  inspect: inspectTerminal,
  connect: terminalSocket,
}
