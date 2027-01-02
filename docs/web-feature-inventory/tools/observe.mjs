// Test process only. Record contract identifiers, never URLs, payloads, cookies or page content.
import { createRequire } from 'node:module'
import { appendFileSync, readFileSync } from 'node:fs'
import { join, dirname, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { getCallSites } from 'node:util'
import assert from 'node:assert/strict'

const lab = process.env.RC_INVENTORY_LAB
const load = createRequire(join(lab, 'run/frontend/package.json'))
const { chromium, webkit, firefox } = load('playwright')
const { paths } = JSON.parse(readFileSync(join(lab, 'original/docs/api-v2.json')))
const routes = Object.entries(paths)
  .flatMap(([path, ops]) =>
    Object.keys(ops).map((method) => ({
      key: method.toUpperCase() + ' ' + path,
      re: new RegExp('^' + method.toUpperCase() + ' ' + path.replace(/\{[^}]+\}/g, '[^/]+') + '$'),
      literals: path.split('/').filter((p) => !p.startsWith('{')).length,
    })),
  )
  .sort((a, b) => b.literals - a.literals)

const app = join(lab, 'run')
const local = resolve(dirname(fileURLToPath(import.meta.url)), '../tests')
const events = JSON.parse(readFileSync(join(lab, 'original/docs/events-v2.json')))
const ws = new Set([events['x-path'], events['x-ssh-terminal'].path])
const seen = new Set()
function mark(key) {
  if (seen.has(key)) return
  seen.add(key)
  appendFileSync(join(process.env.NODE_V8_COVERAGE, 'observed.txt'), key + '\n')
}
for (const engine of [chromium, webkit, firefox]) {
  const launch = engine.launch.bind(engine)
  engine.launch = async (...args) => {
    const browser = await launch(...args)
    const newContext = browser.newContext.bind(browser)
    browser.newContext = async (...options) => {
      const context = await newContext(...options)
      if (process.env.RC_INVENTORY_OBSERVE === '1') {
        const { observeControls } = await import('./probe.mjs')
        await observeControls(context)
      }
      context.on('page', (page) =>
        page.on('websocket', (socket) => {
          const url = new URL(socket.url())
          if (['127.0.0.1', 'localhost'].includes(url.hostname) && ws.has(url.pathname))
            mark('WEBSOCKET ' + url.pathname)
        }),
      )
      context.on('request', (req) => {
        const url = new URL(req.url())
        if (!['127.0.0.1', 'localhost'].includes(url.hostname) || !url.pathname.startsWith('/api/v2/')) return
        const entry = routes.find((r) => r.re.test(req.method() + ' ' + url.pathname))
        if (entry) mark(entry.key)
      })
      return context
    }
    return browser
  }
}

// Count successful, synchronous assertions separately from driver line hits. Never collect arguments.
// Promise-returning assertions and Playwright waits remain ordinary driver evidence.
if (process.env.RC_INVENTORY_OBSERVE !== '1') {
  const counters = new Map()
  const methods = [
    'ok',
    'equal',
    'strictEqual',
    'deepEqual',
    'deepStrictEqual',
    'match',
    'doesNotMatch',
    'notEqual',
    'notStrictEqual',
    'notDeepEqual',
    'notDeepStrictEqual',
    'throws',
    'doesNotThrow',
    'ifError',
    'partialDeepStrictEqual',
  ]
  for (const key of methods) {
    if (typeof assert[key] !== 'function') continue
    assert[key] = new Proxy(assert[key], {
      apply(target, receiver, args) {
        const result = Reflect.apply(target, receiver, args)
        const site = getCallSites(2)[1]
        if (site?.scriptName?.startsWith('file:///')) {
          const file = fileURLToPath(site.scriptName)
          const path = file.startsWith(local + '/')
            ? 'docs/web-feature-inventory/tests/' + relative(local, file)
            : file.startsWith(app + '/frontend/tests/')
              ? relative(app, file)
              : null
          if (path) {
            const ref = path + ':' + site.lineNumber
            counters.set(ref, 1 + (counters.get(ref) || 0))
          }
        }
        return result
      },
    })
  }
  process.on('exit', () => {
    if (counters.size)
      appendFileSync(
        join(process.env.NODE_V8_COVERAGE, 'assertions.jsonl'),
        JSON.stringify(Object.fromEntries(counters)) + '\n',
      )
  })
}
