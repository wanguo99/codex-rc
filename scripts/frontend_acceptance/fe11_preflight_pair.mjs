// Reuse the H099 checks through explicit cancellation. Never authorize H100.
import { check } from './registry_fixture.mjs'
import { release } from './plan_release_pair.mjs'
import { scope, task, reads } from './task_fixture_pair.mjs'

await task(async (page, activate, writes) => {
  await release(page, activate, true)
  const path = scope.path + '/plan-release'
  const endpoint = path + '?epoch=' + encodeURIComponent(scope.epoch)
  const received = reads.filter((r) => r.url() === endpoint)
  check(
    'FE11.H099.readonly',
    received.length === 6 &&
      received.every((r) => r.ok() && !r.headers()['x-rc-stub']) &&
      !writes.some((url) => url.startsWith(path)),
    '只读预检覆盖未保存、忙碌、不可核实、已有目标、排队中和可确认，取消后未提交 H100',
  )
})
