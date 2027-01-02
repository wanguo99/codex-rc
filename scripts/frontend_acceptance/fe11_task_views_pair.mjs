// Use the current plan prompt only for explicitly selected clarification scenarios.
import { fixture, narrow, pair } from './registry_fixture.mjs'
import { reader } from './plan_fixture.mjs'

const variant = process.env.RC_FE11_TASK_VIEWS
const loaders = {
  entries: () => import('./plan_entries_pair.mjs'),
  navigation: () => import('./plan_navigation_pair.mjs'),
  parent: () => import('./plan_parent_pair.mjs'),
  child: () => import('./plan_child_pair.mjs'),
  follow: () => import('./plan_follow_pair.mjs'),
  start: () => import('./plan_clarification_pair.mjs'),
  steer: () => import('./plan_clarification_pair.mjs'),
}
const { run, permit } = await loaders[variant]()
const current = ['start', 'steer'].includes(variant) ? process.env.RC_FE11_TASK_PROMPT : true
if (!current) throw Error('missing current prompt')
await pair(() =>
  fixture(narrow, (page, writes, activate) => run(page, writes, activate, current), permit ?? reader.permit),
)
