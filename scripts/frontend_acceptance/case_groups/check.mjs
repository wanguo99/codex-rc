// Only the case ID and its source location belong in evidence. Never persist values.
import assert from 'node:assert/strict'
import { appendFileSync } from 'node:fs'
import { basename } from 'node:path'
import { fileURLToPath } from 'node:url'
import { getCallSites } from 'node:util'

export function check(id, actual, expected) {
  assert.match(id, /^W\d{2}-\d{3}$/)
  assert.deepStrictEqual(actual, expected, id)
  const site = getCallSites(2)[1]
  const group = basename(fileURLToPath(site.scriptName), '.mjs')
  const entry = { id, line: site.lineNumber, group }
  appendFileSync(new URL('../../cases.jsonl', import.meta.url), JSON.stringify(entry) + '\n')
}

export function cancellation(page) {
  return {
    chromium: 'net::ERR_ABORTED',
    firefox: 'NS_BINDING_ABORTED',
    webkit: 'Load request cancelled',
  }[page.context().browser().browserType().name()]
}
