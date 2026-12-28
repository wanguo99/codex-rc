// Keep both the real backend identity and the legacy Python/Rust branches intact.
const selected = process.env.RC_FE11_CAPABILITY
delete process.env.RC_FE11_CAPABILITY
if (selected === 'activity') {
  const { activity } = await import('./activity_pair.mjs')
  await activity()
} else if (selected === 'children') {
  const { childHistory } = await import('./child_history_pair.mjs')
  await childHistory()
} else if (selected === 'receipts-same' || selected === 'receipts-distinct') {
  const { parallel } = await import('./receipt_parallel_pair.mjs')
  await parallel()
} else throw new Error('Unknown capability')
