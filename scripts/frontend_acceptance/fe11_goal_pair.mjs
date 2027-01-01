// Reuse the complete result assertions with the real service identity and native trace.
const cases = {
  mode: () => import('./plan_modes_pair.mjs'),
  lifecycle: () => import('./goal_lifecycle_pair.mjs'),
  usage: () => import('./goal_usage_pair.mjs'),
  quiet: () => import('./goal_quiet_pair.mjs'),
  receipt: () => import('./goal_receipt_pair.mjs'),
  launch: () => import('./goal_launch_pair.mjs'),
  switch: () => import('./goal_switch_pair.mjs'),
}
const choice = process.env.RC_TASK_SCENARIO
if (['adopt-default', 'adopt-paused', 'adopt-start'].includes(choice)) {
  process.env.RC_TASK_SCENARIO = choice.slice('adopt-'.length)
  await import('./goal_plan_pair.mjs')
} else if (choice === 'attachment' || choice === 'unbound') {
  process.env.RC_TASK_SCENARIO = choice === 'attachment' ? 'file' : choice
  await import('./goal_attachment_pair.mjs')
} else await cases[choice]()
