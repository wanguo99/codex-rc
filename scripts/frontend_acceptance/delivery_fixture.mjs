// Match an actual receipt to the exact operation, target, thread and action.
// All machine-facing values, including IDs and payloads, stay in this process.
import assert from 'node:assert/strict'
import { api, mode, password, origin, login } from './registry_fixture.mjs'

const python = mode === 'python'
const turn = 'synthetic-turn'
const firstText = 'paired ordinary'
const lostText = 'paired lost reply'
const peerText = 'paired peer'
const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/
let base, selected, thread, target, epoch, serialVerified

function permit(req) {
  if (!selected) return false
  if (req.method() === 'POST') {
    const data = req.postDataJSON()
    if (!uuid.test(data.operationId) || data.connectionEpoch !== epoch) return false
    if (req.url() === selected + '/interrupt') return data.expectedTurnId === turn
    return (
      req.url() === selected + '/messages' &&
      [firstText, lostText, peerText].includes(data.text) &&
      !data.images &&
      !data.files
    )
  }
  if (req.method() !== 'PATCH') return false
  if (req.url() === base + '/preferences') {
    const { connectionEpoch, scope, revision, data } = req.postDataJSON()
    return (
      connectionEpoch === epoch &&
      !!scope &&
      Number.isSafeInteger(revision) &&
      Object.keys(data).sort().join() === 'manualOrder,pins,seen' &&
      !data.pins.length &&
      !data.manualOrder.length &&
      Object.keys(data.seen).length === 1 &&
      !!data.seen[thread]
    )
  }
  if (!req.url().startsWith(selected + '/reading?')) return false
  const params = new URL(req.url()).searchParams
  return params.get('epoch') === epoch && !!params.get('scope') && params.get('archived') === 'false'
}
async function open(page, activate, requireSerial = false) {
  const initial = page.waitForResponse(api + 'targets')
  // Opening a row can mark it as seen before the control read returns.
  // TargetView has no connection epoch. Bind to the row's own projection.
  // The native scan can still be starting on the first authenticated read.
  // Skip only an explicitly incomplete, empty projection. A complete empty
  // response or the wrong target, epoch or row still fails the checks below.
  const starting = []
  const live = page.waitForResponse(async (r) => {
    if (!r.ok() || !r.url().endsWith('/active-threads')) return false
    const data = await r.json()
    if (data.loadedComplete !== false || data.loadedIds.length !== 0) return true
    starting.push({ targetId: data.targetId, epoch: data.epoch })
    return false
  })
  await page.goto(origin)
  const session = await login(page, 'admin', password, activate)
  const recipient = (await (await initial).json()).items[0]
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await row.waitFor()
  const id = await row.getAttribute('data-thread-id')
  target ??= recipient.id
  thread ??= id
  assert.ok(target === recipient.id && id === thread && !!thread)
  base = api + 'targets/' + encodeURIComponent(target)
  selected = base + '/threads/' + encodeURIComponent(thread)
  const projection = await (await live).json()
  epoch ??= projection.epoch
  assert.ok(
    epoch &&
      projection.epoch === epoch &&
      projection.targetId === target &&
      starting.every((row) => row.targetId === target && row.epoch === epoch) &&
      projection.loadedIds.includes(thread),
  )
  const ready = page.waitForResponse(selected + '/control')
  await activate(row)
  const control = await controlReply(await ready, requireSerial)
  assert.ok(epoch && control.epoch === epoch && control.targetId === target && control.thread.id === thread)
  const input = page.getByLabel('会话消息输入', { exact: true })
  await input.waitFor()
  const stop = page.locator('.composer-stop:enabled')
  const send = page.locator('button.send:enabled')
  const writes = [],
    receipts = []
  page.on('request', (req) => {
    if (req.method() === 'POST' && [selected + '/messages', selected + '/interrupt'].includes(req.url()))
      writes.push(req.postDataJSON())
    if (req.method() === 'GET' && req.url().startsWith(base + '/operations/'))
      receipts.push(req.url().slice((base + '/operations/').length))
  })
  const sent = (index) => page.locator('.message.user[data-message-key*="submitted-' + index + '"]')
  return { page, input, stop, send, writes, receipts, activate, sent, session, control }
}
function message(data, text, bound) {
  return (
    uuid.test(data.operationId) &&
    data.connectionEpoch === epoch &&
    data.text === text &&
    data.expectedTurnId === bound &&
    !!data.inputVersion &&
    data.followCurrent === (serialVerified || python ? true : undefined)
  )
}
function matches(data, id, action = 'message', state = 'confirmed') {
  return (
    data.targetId === target &&
    data.threadId === thread &&
    data.operationId === id &&
    data.action === action &&
    data.state === state
  )
}

async function journal(page, id) {
  return page.evaluate(
    ({ id, target, thread, epoch }) => {
      const keys = Object.keys(sessionStorage).filter((k) => k.startsWith('codex-rc.unified.operations.'))
      if (keys.length !== 1) return false
      const locators = JSON.parse(sessionStorage.getItem(keys[0]))
      const entry = locators.find((row) => row.id === id)
      return (
        !!entry &&
        entry.epoch === epoch &&
        entry.target === target &&
        entry.threadId === thread &&
        entry.action === 'message' &&
        Object.keys(entry).sort().join() === 'action,epoch,id,target,threadId'
      )
    },
    { id, target, thread, epoch },
  )
}
async function controlReply(response, requireSerial) {
  const data = await response.json()
  if (requireSerial) {
    assert.ok(
      response.status() === 200 &&
        response.headers()['x-rc-stub'] !== 'true' &&
        data.thread.attached &&
        data.serialMessages === true &&
        data.inputVersion,
    )
    serialVerified = true
  }
  return data
}
export { base, selected, epoch, turn, firstText, peerText, lostText, permit, open, message, matches, journal }
