// The shared workspace is exercised entirely against synthetic wire fixtures.
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { runSessionList } from './workspace/session-list.mjs'
import { runShell } from './workspace/shell.mjs'
import { runCatalogChat } from './workspace/catalog-chat.mjs'
import { runPreferencesCommands } from './workspace/preferences-commands.mjs'
import { runInteractionsSettings } from './workspace/interactions-settings.mjs'
import { runLifecycle } from './workspace/lifecycle.mjs'
import { runRecoveryMarkers } from './workspace/recovery-markers.mjs'
import { runAccountDevices } from './workspace/account-devices.mjs'
import { runRegistration } from './workspace/registration.mjs'

const phases = [
  ['session-list', runSessionList],
  ['shell', runShell],
  ['catalog-chat', runCatalogChat],
  ['preferences-commands', runPreferencesCommands],
  ['interactions-settings', runInteractionsSettings],
  ['lifecycle', runLifecycle],
  ['recovery-markers', runRecoveryMarkers],
  ['account-devices', runAccountDevices],
  ['registration', runRegistration],
]
const args = process.argv.slice(2)
const through =
  args.length === 0 ? phases.at(-1)[0] : args.length === 2 && args[0] === '--through' ? args[1] : null
if (!phases.some(([name]) => name === through))
  throw new Error('Expected --through ' + phases.map(([name]) => name).join('|'))
await withWorkspaceFixture(async (context) => {
  for (const [name, run] of phases) {
    await run(context)
    console.log('PASS workspace phase:', name, '(' + engine + ')')
    if (name === through) break
  }
})
if (!args.length || through === phases.at(-1)[0]) console.log('PASS shared reader: central (' + engine + ')')
else console.log('PASS workspace through ' + through + ' (' + engine + ')')
