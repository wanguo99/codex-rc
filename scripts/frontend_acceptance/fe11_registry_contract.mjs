// Require the same account features on the FE11 loopback fixture. Historical
// standalone probes still exercise the exact expectations of their original backend.
import { fileURLToPath } from 'node:url'
import { mode } from './registry_fixture.mjs'

const entry = fileURLToPath(new URL('./fe11_registry_pair.mjs', import.meta.url))
export const requireRegistry = mode === 'python' || process.argv[1] === entry
