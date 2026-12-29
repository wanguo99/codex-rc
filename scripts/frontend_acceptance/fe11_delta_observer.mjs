// Variant of the inventory observer for FE11's standalone node:test entries.
// Record successful synchronous result assertions made by the entry itself.
// No application data, control arguments, error text or absolute paths are saved.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { appendFileSync, readFileSync } from 'node:fs'
import { relative, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { getCallSites } from 'node:util'

if (process.env.NODE_TEST_CONTEXT && process.env.RC_FE11_HITS && process.argv[1]) {
  const entry = resolve(process.argv[1])
  const path = relative(process.cwd(), entry)
  const source = pathToFileURL(entry).href
  const sha256 = createHash('sha256').update(readFileSync(entry)).digest('hex')
  const engine = process.env.PLAYWRIGHT_BROWSER
  const observations = {}
  for (const name of ['ok', 'equal', 'deepEqual', 'match', 'doesNotMatch', 'notEqual']) {
    assert[name] = new Proxy(assert[name], {
      apply(target, receiver, args) {
        const result = Reflect.apply(target, receiver, args)
        const site = getCallSites(2)[1]
        if (site?.scriptName === source) {
          const key = site.lineNumber
          observations[key] = (observations[key] ?? 0) + 1
        }
        return result
      },
    })
  }
  process.on('exit', (code) => {
    const data = { engine, path, sha256, code, observations }
    appendFileSync(process.env.RC_FE11_HITS, JSON.stringify(data) + '\n', { mode: 0o600 })
  })
}
