// Private lab only. The historical observer counts synchronous assertions.
// Capture the caller now and record a successful asynchronous assertion only
// after it resolves. Never persist arguments, results or rejection messages.
import assert from 'node:assert/strict'
import { appendFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { getCallSites } from 'node:util'

const lab = process.env.RC_INVENTORY_LAB
if (lab && process.env.RC_ASSERT_DIR === lab && process.env.RC_INVENTORY_OBSERVE !== '1') {
  const hits = new Map()
  for (const method of ['rejects', 'doesNotReject']) {
    assert[method] = new Proxy(assert[method], {
      apply(target, receiver, args) {
        const site = getCallSites(2)[1]
        const value = Reflect.apply(target, receiver, args)
        if (!site?.scriptName?.startsWith('file:///')) return value
        const file = relative(lab, fileURLToPath(site.scriptName))
        const path = file.startsWith('tests/')
          ? 'docs/web-feature-inventory/' + file
          : file.startsWith('run/frontend/tests/')
            ? file.slice(4)
            : null
        if (!path) return value
        const key = path + ':' + site.lineNumber
        return value.then((result) => {
          hits.set(key, (hits.get(key) ?? 0) + 1)
          return result
        })
      },
    })
  }
  process.on('exit', () => {
    if (hits.size)
      appendFileSync(join(lab, 'assertions.jsonl'), JSON.stringify(Object.fromEntries(hits)) + '\n')
  })
}
