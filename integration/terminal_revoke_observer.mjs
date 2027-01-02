// Imported only by a private mock-workspace test copy. Never send requests,
// input, terminal controls, or a new response body from the observer.
import assert from 'node:assert/strict'
import { EventEmitter, once } from 'node:events'

export function observe(ctx, mode) {
  const { page, versions } = ctx
  const pending = new EventEmitter()
  const gate = Promise.withResolvers()
  const byRequest = new WeakMap()
  const observations = []
  const data = { mode, observations, selected: 0, selectedGrant: null, held: 0, detached: false,
    checked: false, mismatched: false, socketClosed: 0 }
  let count = 0
  let phase = 0
  let writes = null
  let scans = null

  // The fixture calls this immediately before its ordinary route.fulfill.
  // A held result is cloned by the fixture while its original flag is true.
  globalThis.rosterObservation = (req, body) => {
    const target = body.items.find((item) => item.id === 'east')
    const record = {
      number: observations.length + 1,
      generated: ++count,
      phase,
      delivered: 0,
      delivery: null,
      grant: target.manageable,
      online: target.connectionState === 'online',
      revision: target.configRevision,
      restricted: target.terminalRestricted,
    }
    observations.push(record)
    byRequest.set(req, record)
    if (phase === 1 && !data.held) {
      data.held = record.number
      pending.emit('held')
      return gate.promise
    }
  }
  page.on('response', (response) => {
    const row = byRequest.get(response.request())
    if (!row) return
    row.delivered = ++count
    row.delivery = phase
    row.status = response.status()
    if (row.number === data.held) pending.emit('delivered')
  })
  return {
    data,
    async prepare(closed) {
      closed.on('closed', () => {
        data.socketClosed++
        data.closedAt = ++count
      })
      if (mode === 'passive') return
      const waiting = once(pending, 'held', { signal: AbortSignal.timeout(6000) })
      phase = 1
      versions.west.epoch = 'west-before-change'
      ctx.publish()
      await waiting
      const row = observations[data.held - 1]
      assert.ok(row.grant && row.online && !row.restricted && row.revision === 1)
      if (mode === 'early') {
        const received = once(pending, 'delivered', { signal: AbortSignal.timeout(6000) })
        gate.resolve()
        await received
      }
    },
    mark() {
      phase = 2
      data.changedAt = ++count
      writes = ctx.writes.length
      scans = ctx.scanWrites.length
    },
    release() {
      gate.resolve()
    },
    get condition() {
      if (mode !== 'matched') return '**/api/v2/targets'
      // Independent control only. Require the same successful GET plus
      // the actual new state at the same configuration revision.
      return async (response) => {
        if (new URL(response.url()).pathname !== '/api/v2/targets' ||
            response.request().method() !== 'GET' || !response.ok()) return false
        const target = (await response.json()).items.find((item) => item.id === 'east')
        return target?.configRevision === 1 && target.connectionState === 'online' &&
          target.manageable === false && target.terminalRestricted === false
      }
    },
    select(response, target) {
      data.selected = byRequest.get(response.request()).number
      data.selectedGrant = target.manageable
    },
    async finish(pane, counters) {
      gate.resolve()
      data.panes = await pane.count()
      data.traffic = counters()
      data.writes = writes === null ? null : ctx.writes.length - writes
      data.scans = scans === null ? null : ctx.scanWrites.length - scans
      data.sameEpoch = versions.east.epoch === 'east-epoch'
      console.log('REVOKE ' + JSON.stringify(data))
    },
  }
}
