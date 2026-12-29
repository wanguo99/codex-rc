// Observe successful assertions in the selected tests. Do not record their arguments.
import assert from 'node:assert/strict'
import { writeFileSync } from 'node:fs'
import { relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { getCallSites } from 'node:util'

const hits = new Map()
const probe = new URL('./fe11_mobile_preferences.mjs', import.meta.url).href
for (const name of [
  'equal',
  'deepEqual',
  'notEqual',
  'notDeepEqual',
  'ok',
  'match',
  'doesNotMatch',
  'strictEqual',
]) {
  const original = assert[name]
  assert[name] = function (...args) {
    const result = original(...args)
    const site = getCallSites(2)[1]
    if (site?.scriptName.startsWith('file:')) {
      const path =
        site.scriptName === probe
          ? 'scripts/frontend_acceptance/fe11_mobile_preferences.mjs'
          : relative(process.cwd(), fileURLToPath(site.scriptName))
      if (path.startsWith('tests/') || site.scriptName === probe) {
        const key = (path.startsWith('tests/') ? 'frontend/' : '') + path + ':' + site.lineNumber
        hits.set(key, (hits.get(key) ?? 0) + 1)
      }
    }
    return result
  }
}
process.on('exit', () => {
  if (hits.size)
    writeFileSync(process.env.FE11_MOBILE_HITS, JSON.stringify(Object.fromEntries(hits)), { flag: 'wx' })
})
