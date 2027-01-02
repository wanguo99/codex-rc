// Restrict the read window to this gesture. A later background refresh
// must never supply missing evidence for the pre-dispatch checks.
import { api } from './registry_fixture.mjs'
import { scope, reads } from './task_fixture_pair.mjs'

export function goalReads() {
  const { path, id, target, epoch, base } = scope
  const start = reads.length
  let end
  return {
    beforeWrite(fields) {
      return () => {
        end = reads.length
        return fields
      }
    },
    async observed(matches) {
      const recent = reads.slice(start, end)
      const get = async (url) => {
        const response = recent.findLast((r) => r.url() === url)
        if (
          !response?.ok() ||
          response.request().method() !== 'GET' ||
          response.headers()['x-rc-stub'] === 'true'
        )
          return null
        return response.json()
      }
      const [state, operations, environments] = await Promise.all([
        get(path + '/control'),
        get(base + '/operations?threadId=' + encodeURIComponent(id)),
        get(api + 'targets'),
      ])
      const environment = environments?.items.find((e) => e.id === target && e.connectionState === 'online')
      return !!(
        environment &&
        state?.epoch === epoch &&
        state.targetId === target &&
        state.thread.id === id &&
        state.thread.attached &&
        operations?.items.every((op) => op.threadId === id && op.targetId === target) &&
        matches(state.thread, operations.items, environment)
      )
    },
  }
}
