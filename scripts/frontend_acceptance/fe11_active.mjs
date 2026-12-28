// H052 must be verified before early publication. A later H080 can hide a transient invalid row.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

test('W08-011 validate the active ID bijection before releasing the history page', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, b, versions, sessionRow } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await page.getByRole('button', { name: /加载更多会话/ }).waitFor()
    const scan = page.getByRole('button', { name: '扫描会话', exact: true })
    const base = {
      targetId: 'west',
      epoch: versions.west.epoch,
      loadedIds: [b.id],
      loadedComplete: true,
      nextCursor: null,
    }
    const cases = [
      ['target', { targetId: 'elsewhere' }],
      ['epoch', { epoch: '' }],
      ['cursor', { nextCursor: 'unexpected' }],
      ['missing', { loadedIds: [] }],
      ['extra', { loadedIds: [b.id, 'other'] }],
      ['duplicate ID', { loadedIds: [b.id, b.id] }],
      ['duplicate row', { loadedIds: [b.id, 'other'], duplicate: true }],
      ['valid permutation', { loadedIds: ['other', b.id], valid: true }],
    ]
    const counts = []
    for (const [kind, { duplicate, valid, ...changes }] of cases) {
      const title = '临时投影 ' + kind
      const verified = '已核对目录 ' + kind
      const row = { ...b, title }
      const threads = duplicate
        ? [row, row]
        : valid
          ? [row, { ...row, id: 'other', title: '合法独有项' }]
          : [row]
      const release = Promise.withResolvers()
      let served = false
      const active = async (route) => {
        served = true
        await route.fulfill({ json: { ...base, threads, ...changes } })
      }
      const history = async (route) => {
        if (!served) return route.fallback()
        await release.promise
        await route.fulfill({ json: { ...base, threads: [{ ...b, title: verified }] } })
      }
      const historyPath = '**/targets/west/threads?*'
      const activePath = '**/targets/west/active-threads'
      await page.route(historyPath, history)
      await page.route(activePath, active)
      try {
        const pending = page.waitForRequest((r) => served && r.url().includes('/targets/west/threads?'))
        await scan.click()
        await pending
        await page.evaluate(
          () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
        )
        counts.push([kind, await sessionRow(title).count(), await sessionRow('项目 A').count()])
        release.resolve()
        await sessionRow(verified).waitFor()
        assert.equal(await sessionRow(title).count(), 0)
        assert.equal(await sessionRow(verified).count(), 1)
        if (valid) assert.equal(await sessionRow('合法独有项').count(), 1)
      } finally {
        release.resolve()
        await page.unroute(activePath, active)
        await page.unroute(historyPath, history)
      }
    }
    assert.deepEqual(
      counts,
      cases.map(([kind, { valid }]) => [kind, valid ? 1 : 0, 1]),
    )
  }))
