import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'
// All four targets reuse 500 raw IDs. The live projection is independent
// of the bounded 30-entry history response. No history cursor is followed.
const count = 500
// The inputs are local dist directories. Alternate A/B and B/A to limit warm-up bias.
assert.equal(engine, 'chromium', 'Heap readings in this fixture require Chromium CDP')
const runs = Number(process.env.RC_CATALOG_SAMPLES ?? 1)
// Separate diagnostic runs from the timing baseline. Collecting garbage changes frame delays.
const collect = process.env.RC_CATALOG_GC === '1'
assert.ok(Number.isSafeInteger(runs) && runs > 0)
const builds = [
  ...process.argv.slice(2).map((p) => resolve(p)),
  fileURLToPath(new URL('../dist', import.meta.url)),
]
const records = builds.map(() => [])
async function measure(index) {
  await withWorkspaceFixture(
    async (c) => {
      const { page, targets, preferences, versions, row } = c
      const cdp = await page.context().newCDPSession(page)
      async function heap() {
        if (collect) await cdp.send('HeapProfiler.collectGarbage')
        return (await cdp.send('Runtime.getHeapUsage')).usedSize
      }
      c.updateAttention(false, undefined, false)
      for (const [id, scope] of [
        ['north', 'c'],
        ['south', 'd'],
      ]) {
        targets.push({ ...targets[1], id, label: id })
        versions[id] = { epoch: id + '-epoch', revision: 1 }
        preferences[id] = {
          scope: scope.repeat(64),
          revision: 0,
          writable: true,
          data: { pins: [], manualOrder: [], seen: {} },
        }
      }
      const samples = new Map()
      for (const [index, target] of targets.entries()) {
        const id = target.id
        versions[id].preferencesRevision = 0
        samples.set(
          id,
          Array.from({ length: count }, (_, i) => ({
            ...row('thread-' + i, index === 0 && i === 0 ? '项目 A' : id + '-' + i),
            lastInputAt: 5_000 - index - i * 4,
          })),
        )
      }
      assert.equal(targets.length, 4)
      const activeTargets = new Set(),
        historyTargets = new Set()
      let continuations = 0
      await page.route(
        (url) => /^\/api\/v2\/targets\/[^/]+\/(active-threads|threads)$/.test(url.pathname),
        (route) => {
          const url = new URL(route.request().url())
          const id = url.pathname.split('/')[4]
          const active = url.pathname.endsWith('/active-threads')
          if (url.searchParams.has('cursor')) continuations++
          if (!active) assert.equal(url.searchParams.get('limit'), '30')
          const requested = active ? activeTargets : historyTargets
          requested.add(id)
          const rows = samples.get(id)
          return route.fulfill({
            json: {
              targetId: id,
              epoch: versions[id].epoch,
              threads: active ? rows : rows.slice(0, 30),
              nextCursor: active ? null : 'more',
              loadedIds: rows.map((r) => r.id),
              loadedComplete: true,
            },
          })
        },
      )
      await page.addInitScript(() => {
        const stats = (window.stats = { long: [] })
        new PerformanceObserver((list) =>
          stats.long.push(...list.getEntries().map((e) => [Math.round(e.startTime), Math.round(e.duration)])),
        ).observe({ type: 'longtask' })
        const watch = new MutationObserver(() => {
          const rows = document.querySelectorAll('.thread-list .thread-entry').length
          if (rows && !stats.first) {
            stats.first = performance.now()
            stats.firstRows = rows
            requestAnimationFrame(() => {
              stats.firstPaint = performance.now()
            })
          }
          if (rows === 2000 && !stats.all) {
            stats.all = performance.now()
            watch.disconnect()
            requestAnimationFrame(() => {
              stats.fullPaint = performance.now()
            })
          }
        })
        watch.observe(document, { childList: true, subtree: true })
      })
      await loginWorkspace(c, { expectedRows: count * 4 })
      await page.waitForFunction(
        () =>
          window.stats.fullPaint &&
          document.querySelectorAll('.thread-list .row-reorderable').length === 2000,
      )
      await page.waitForFunction(() => document.querySelectorAll('.thread-list .reader-row').length === 4)
      const heap1 = await heap()
      // Start with a real mouse press. The same six moves per animation
      // frame keep input frequency independent of the machine's Playwright latency.
      const first = page.locator('.thread-list .thread-row').first()
      const { x, y, h } = await first.evaluate((row) => {
        row.addEventListener(
          'pointerdown',
          (e) => {
            window.pid = e.pointerId
          },
          { once: true },
        )
        const b = row.getBoundingClientRect()
        return { x: b.left + 55, y: b.top + 15, h: b.height }
      })
      await page.mouse.move(x, y)
      await page.mouse.down()
      await page.mouse.move(x, y + h)
      await page.waitForFunction(() => !!document.querySelector('.drag-preview'))
      const result = await first.evaluate(
        async (row, { x, y, h }) => {
          const measure = Element.prototype.getBoundingClientRect
          let reads = 0
          Element.prototype.getBoundingClientRect = function () {
            if (this.classList.contains('thread-entry')) reads++
            return measure.call(this)
          }
          const next = () => new Promise(requestAnimationFrame)
          await next()
          const measured = window.stats
          const start = performance
            .getEntriesByType('resource')
            .find((r) => r.name.endsWith('/api/v2/targets')).startTime
          const drag = performance.now()
          let now = drag
          const gaps = []
          try {
            for (let i = 0; i < 14; i++) {
              for (let n = 0; n < 6; n++)
                row.dispatchEvent(
                  new PointerEvent('pointermove', {
                    pointerId: window.pid,
                    isPrimary: true,
                    clientX: x,
                    clientY: y + h * (1 + ((i + n) % 4)),
                  }),
                )
              await next()
              const time = performance.now()
              gaps.push(Math.round((time - now) * 10) / 10)
              now = time
            }
          } finally {
            Element.prototype.getBoundingClientRect = measure
          }
          document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
          await next()
          return {
            firstRows: measured.firstRows,
            first: Math.round(measured.firstPaint - start),
            full: Math.round(measured.fullPaint - start),
            dom: document.querySelectorAll('*').length,
            loadLong: measured.long.filter((e) => e[0] >= start && e[0] < drag),
            dragLong: measured.long.filter((e) => e[0] >= drag),
            reads,
            gaps,
          }
        },
        { x, y, h },
      )
      await page.mouse.up()
      await page.locator('.drag-preview').waitFor({ state: 'detached' })
      const heap2 = await heap()
      assert.equal(continuations, 0)
      assert.equal(c.sessionOrderWrites.length, 0)
      assert.equal(activeTargets.size, 4)
      assert.equal(historyTargets.size, 4)
      assert.equal(c.lifecycleWrites.length, 0)
      assert.equal(c.commandWrites.length, 0)
      assert.equal(await page.locator('.drag-preview').count(), 0)
      assert.equal(
        await page
          .locator('.thread-entry')
          .evaluateAll((rows) => new Set(rows.map((el) => el.dataset.sessionKey)).size),
        count * 4,
      )
      assert.ok(result.first > 0 && result.full >= result.first && result.reads > 0)
      const sample = {
        index,
        iteration: records[index].length + 1,
        collect,
        heap1,
        heap2,
        heapDelta: heap2 - heap1,
        ...result,
      }
      records[index].push(sample)
      console.log(JSON.stringify(sample))
      await cdp.detach()
    },
    { assets: builds[index] },
  )
}
const percentile = (data, p) => [...data].sort((a, b) => a - b)[Math.ceil(data.length * p) - 1]
for (let i = 0; i < runs; i++) {
  const list = builds.map((_, n) => n)
  if (i % 2) list.reverse()
  for (const index of list) await measure(index)
}
for (const [index, group] of records.entries()) {
  const median = (select) => percentile(group.map(select), 0.5)
  console.log(
    JSON.stringify({
      index,
      samples: runs,
      collect,
      engine,
      firstRows: median((s) => s.firstRows),
      firstFrameMs: median((s) => s.first),
      allRowsMs: median((s) => s.full),
      dom: median((s) => s.dom),
      loadLongTasks: median((s) => s.loadLong.length),
      dragLongTasks: median((s) => s.dragLong.length),
      dragFrameP95: percentile(
        group.flatMap((s) => s.gaps),
        0.95,
      ),
      rectReads: median((s) => s.reads),
      heapBytes: median((s) => s.heap1),
      heapDelta: median((s) => s.heapDelta),
    }),
  )
}
