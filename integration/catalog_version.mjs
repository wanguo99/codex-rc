// Fixed 001 pages and the original workspace fixture. Only valid, synthetic E04 snapshots.
import assert from 'node:assert/strict'
import { networkInterfaces } from 'node:os'
import { setTimeout as pause } from 'node:timers/promises'
import { withWorkspaceFixture } from './tests/workspace/fixture.mjs'
import { loginWorkspace } from './tests/workspace/login.mjs'

assert.equal(process.env.RC_CATALOG_VERSION, '001')
assert.ok(Object.values(networkInterfaces()).flat().every((address) => address.internal))
const name = process.argv[2]
assert.ok(['legacy', 'mixed', 'unversioned', 'current'].includes(name))
const noSchema = ['legacy', 'unversioned'].includes(name)
const missingEast = ['legacy', 'mixed'].includes(name)
const stages = {}
let stage = 'setup'

function envelope(ctx, full) {
  const targets = {}
  for (const [key, version] of Object.entries(ctx.versions)) {
    const item = (targets[key] = { epoch: version.epoch, revision: version.revision })
    if (full || !(name === 'legacy' || (name === 'mixed' && key === 'west')))
      item.catalogRevision = version.revision
    if (full || !(name === 'legacy' || (name === 'mixed' && key === 'east')))
      item.preferencesRevision = ctx.preferences[key].revision
  }
  return {
    type: 'targets.changed',
    ...(full || !noSchema ? { schemaVersion: 2, transcriptRecoveryV1: true } : {}),
    targets,
  }
}

async function sample(ctx) {
  const { page, controls, managementRow, preferences, versions, a, b, a2 } = ctx
  page.setDefaultTimeout(5000)
  const outstanding = new Set()
  let last = Date.now()
  const requests = []
  let errors = 0
  page.on('pageerror', () => errors++)
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname
    if (!path.startsWith(ctx.api + '/')) return
    outstanding.add(request)
    last = Date.now()
    const match = path.match(/^\/api\/v2\/targets\/(east|west)\/(preferences|threads|active-threads|pending)$/)
    const key = match ? match[1] + '.' + match[2] : path === ctx.api + '/targets' ? 'targets' : 'other'
    requests.push(request.method() === 'GET' ? key : 'writes')
  })
  function done(request) {
    if (outstanding.delete(request)) last = Date.now()
  }
  page.on('requestfinished', done)
  page.on('requestfailed', (request) => {
    if (outstanding.has(request)) errors++
    done(request)
  })
  page.on('response', (reply) => {
    if (outstanding.has(reply.request()) && !reply.ok()) errors++
  })
  async function settle() {
    const deadline = Date.now() + 4000
    do {
      await pause(25)
      assert.ok(Date.now() < deadline)
    } while (outstanding.size || Date.now() - last < 150)
    assert.equal(errors, 0)
  }

  await page.clock.install()
  await page.clock.pauseAt(new Date(Date.now() + 60000))
  await loginWorkspace(ctx)
  await page.clock.runFor(1000)
  await settle()
  const socket = controls.eventSocket
  assert.ok(socket)
  const before = ctx.writes.length
  requests.length = 0

  async function observe(pinned) {
    await settle()
    assert.equal(controls.eventSocket, socket)
    for (const [target, row] of [['east', a], ['east', a2], ['west', b]]) {
      const entry = managementRow(row.title, target)
      await entry.locator('.thread-row').waitFor({ state: 'visible' })
      assert.equal(await entry.count(), 1)
      assert.deepEqual(JSON.parse(await entry.getAttribute('data-session-key')), [
        target, versions[target].epoch, row.id,
      ])
      assert.equal(await entry.getByTitle('已置顶').count(), +(pinned && row === a))
    }
    assert.equal(await page.locator('.thread-row').count(), 3)
    const counts = { writes: 0 }
    for (const key of requests.splice(0)) counts[key] = (counts[key] ?? 0) + 1
    stages[stage] = { counts, eastPinned: pinned, scopedRows: 3 }
    assert.equal(counts.writes, 0)
    assert.equal(ctx.writes.length, before)
    assert.equal(ctx.scanWrites.length, 0)
  }

  async function publish(full, pinned, title) {
    if (title) {
      a.title = title + ' A'
      b.title = title + ' B'
      versions.east.revision++
      versions.west.revision++
    }
    socket.send(JSON.stringify(envelope(ctx, full)))
    // Deliver the browser message before advancing the workspace's 250 ms refresh timer.
    await page.evaluate(() => document.visibilityState)
    await page.clock.runFor(1000)
    // The last full poll started at about t=10.25 s. At t=13 s the same
    // two epochs are still inside the six-second live refresh interval.
    if (stage === 'current') {
      await settle()
      for (const [target, title] of [['east', '首帧 A'], ['west', '首帧 B']])
        assert.equal(await managementRow(title, target).locator('.thread-row').isVisible(), true)
      assert.equal(requests.filter((key) => key.endsWith('threads')).length, 0)
      await page.clock.runFor(4000)
    }
    await observe(pinned)
  }

  stage = 'first'
  await publish(false, false, '首帧')
  stage = 'poll'
  preferences.east.data.pins = [a.id]
  preferences.east.revision++
  await page.clock.runFor(10000)
  await observe(missingEast)
  stage = 'current'
  await publish(true, true, '恢复')
  stage = 'nextPoll'
  await page.clock.runFor(10000)
  await observe(true)
  stage = 'change'
  preferences.east.data.pins = []
  preferences.east.revision++
  await publish(true, false)

  // An explicit selection is distinct from the passive list refresh intervals above.
  stage = 'selection'
  await managementRow(a.title, 'east').locator('.thread-row').click()
  await controls.waitForLiveSelection('east', a.id)
  assert.equal(controls.liveSelection.scope.epoch, versions.east.epoch)
  assert.equal(controls.liveSelection.transcriptRecoveryV1, noSchema ? undefined : true)
  await settle()
  assert.equal(controls.eventSocket, socket)
  stages.selection = {
    recovery: controls.liveSelection.transcriptRecoveryV1 === true,
    writes: requests.filter((key) => key === 'writes').length,
  }
}

let line = null
try {
  await withWorkspaceFixture(sample, { holdVersions: () => true })
} catch (error) {
  line = Number(error.stack?.match(/catalog_version\.mjs:(\d+)/)?.[1] ?? 0)
  process.exitCode = 1
}
process.stdout.write(JSON.stringify({ name, stages, stage, line }) + '\n')
