// Require the full scoped-read contract, including public item projections.
const probes = {
  history: () => import('./activity_history_pair.mjs'),
  earlier: () => import('./activity_earlier_pair.mjs'),
  outputs: () => import('./activity_outputs_pair.mjs'),
}
const probe = probes[process.env.RC_FE11_ACTIVITY]
delete process.env.RC_FE11_ACTIVITY
const { activity } = await probe()
await activity()
