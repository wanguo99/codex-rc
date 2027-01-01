// Preserve every entry's original per-action allowlist, including read-only diagnostics.
import { fixture, narrow, pair } from './registry_fixture.mjs'

const scenario = process.env.RC_FE11_ARCHIVE
const loaders = {
  pins: () => import('./list_preferences_pair.mjs'),
  copy: () => import('./menu_copy_pair.mjs'),
}
const { run, permit } = await loaders[scenario]()
await pair(() => fixture(narrow, (page, writes, activate) => run(page, writes, activate, true), permit))
