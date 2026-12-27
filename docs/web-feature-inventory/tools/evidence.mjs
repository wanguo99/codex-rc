// Node ran the test driver. These hits say nothing about uninstrumented branches in the browser.
import { join, relative, resolve, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { readFileSync, writeFileSync, existsSync, readdirSync } from 'node:fs'
import assert from 'node:assert/strict'

const lab = resolve(process.argv[2])
const tests = resolve(dirname(fileURLToPath(import.meta.url)), '../tests')
const project = join(lab, 'run')
const logs = join(lab, 'logs')
const read = (f) => readFileSync(f, 'utf8')
const summaries = {}

for (const marker of readdirSync(logs)
  .filter((p) => p.endsWith('.coverage'))
  .sort()) {
  const key = marker.slice(0, -9)
  const log = read(join(logs, key + '.log'))
  const data = read(join(logs, marker)).trim()
  // Python's tempfile and Bash mktemp both create single-component directory names.
  assert.match(data, /^[a-z0-9:-]+\.[a-zA-Z0-9_]+$/)
  assert.equal(data.split('.')[0], key)
  const dir = join(lab, 'coverage', data)
  const passed = log.trimEnd().split('\n').at(-1) === 'PASS ' + key
  const count = (field) => Number(log.match(new RegExp('^# ' + field + ' (\\d+)$', 'm'))?.[1] ?? 0)
  const summary = (summaries[key] = {
    passed,
    ok: count('pass'),
    failed: count('fail'),
    skipped: count('skipped'),
    files: {},
    network: [],
    assertions: {},
  })
  if (!passed) continue
  const observed = join(dir, 'observed.txt')
  if (existsSync(observed))
    summary.network = [...new Set(read(observed).trim().split('\n').filter(Boolean))].sort()
  const checks = join(dir, 'assertions.jsonl')
  if (existsSync(checks)) {
    for (const row of read(checks).trim().split('\n')) {
      for (const [ref, n] of Object.entries(JSON.parse(row))) {
        summary.assertions[ref] = (summary.assertions[ref] || 0) + n
      }
    }
  }
  const hits = new Map()
  for (const file of readdirSync(dir).filter((f) => f.startsWith('coverage-') && f.endsWith('.json'))) {
    const scripts = JSON.parse(read(join(dir, file))).result
    for (const script of scripts) {
      if (!script.url.startsWith('file:///')) continue
      const path = fileURLToPath(script.url)
      let name
      if (path.startsWith(tests + '/')) name = 'docs/web-feature-inventory/tests/' + relative(tests, path)
      else if (path.startsWith(join(project, 'frontend/tests/'))) name = relative(project, path)
      else continue
      const src = read(path)
      const executed = new Uint8Array(src.length)
      // UTF-16 offsets as reported by V8. More specific ranges override enclosing functions.
      const ranges = script.functions.flatMap((fn) => fn.ranges)
      ranges.sort((a, b) => a.startOffset - b.startOffset || b.endOffset - a.endOffset)
      for (const r of ranges) executed.fill(r.count > 0 ? 1 : 0, r.startOffset, r.endOffset)
      if (!hits.has(name)) hits.set(name, new Set())
      const hit = hits.get(name)
      let offset = 0
      for (const [index, line] of src.split('\n').entries()) {
        const first = line.search(/\S/)
        if (first >= 0 && executed[offset + first] && !/^\s*(?:[{}()[\].,;]*$|\/\/|\/\*|\*)/.test(line))
          hit.add(index + 1)
        offset += line.length + 1
      }
    }
  }
  for (const [name, items] of [...hits].sort(([a], [b]) => a.localeCompare(b))) {
    summary.files[name] = [...items].sort((a, b) => a - b)
  }
}
writeFileSync(join(lab, 'evidence.json'), JSON.stringify(summaries))
for (const [suite, s] of Object.entries(summaries))
  console.log(suite, s.passed ? 'PASS' : 'MISSING / FAILED', s.ok || '', s.network.length + ' routes')
