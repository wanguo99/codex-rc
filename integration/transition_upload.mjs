// Run inside the fixture's isolated Playwright context after its request allowlist.
import assert from 'node:assert/strict'
import { setTimeout as delay } from 'node:timers/promises'

const started = Promise.withResolvers()
const resume = Promise.withResolvers()
const finished = Promise.withResolvers()
let posts = 0

export async function dispatch(route) {
  const req = route.request()
  if (req.method() !== 'POST' || !new URL(req.url()).pathname.endsWith('/project-files')) {
    return route.continue()
  }
  try {
    assert.equal(++posts, 1)
    // A single request to the selected service. No alternate host, redirection or retry.
    const response = await route.fetch({ maxRetries: 0, maxRedirects: 0, timeout: 4000 })
    assert.equal(response.status(), 201)
    assert.deepEqual(await response.json(), { name: 'original.bin', size: 20 })
    started.resolve(true)
    if (!(await resume.promise)) throw new Error('incomplete handoff')
    await route.fulfill({ response })
    finished.resolve(true)
  } catch {
    started.resolve(false)
    finished.resolve(false)
    await route.abort().catch(() => {})
  }
}

async function checked(signal) {
  const controller = new AbortController()
  const deadline = delay(4000, false, { signal: controller.signal })
  try {
    assert.equal(await Promise.race([signal, deadline]), true)
    assert.equal(posts, 1)
  } finally {
    controller.abort()
  }
}

export const stored = () => checked(started.promise)
export function release() {
  resume.resolve(true)
  return checked(finished.promise)
}

