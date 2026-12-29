// Full model list, explicitly chosen directories, receipt checks and post-creation actions.
import { fixture, narrow, pair } from './registry_fixture.mjs'

const loaders = {
  paths: () => import('./common_paths_pair.mjs'),
  targets: () => import('./creation_targets_pair.mjs'),
  receipts: () => import('./creation_receipts_pair.mjs'),
  followup: () => import('./creation_followup_pair.mjs'),
  directories: () => import('./directory_writes_pair.mjs'),
}
const { run, permit } = await loaders[process.env.RC_FE11_CREATION]()
await pair(() => fixture(narrow, (page, writes, activate) => run(page, writes, activate, true), permit))
