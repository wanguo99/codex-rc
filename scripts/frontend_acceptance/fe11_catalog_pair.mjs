// Preserve every entry's original per-action allowlist, including read-only diagnostics.
import { fixture, narrow, pair } from './registry_fixture.mjs'

const scenario = process.env.RC_FE11_CATALOG
const loaders = {
  batch: () => import('./batch_pair.mjs'),
  round: () => import('./catalog_batch_round_pair.mjs'),
  recovery: () => import('./catalog_batch_recovery_pair.mjs'),
  manage: () => import('./catalog_manage_pair.mjs'),
  review: () => import('./catalog_review_pair.mjs'),
  search: () => import('./catalog_search_pair.mjs'),
  inspection: () => import('./catalog_inspection_pair.mjs'),
}
const { run, permit } = await loaders[scenario]()
await pair(() => fixture(narrow, (page, writes, activate) => run(page, writes, activate, true), permit))
