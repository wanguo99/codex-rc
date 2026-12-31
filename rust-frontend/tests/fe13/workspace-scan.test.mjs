import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

for (const change of ['epoch', 'revoke', 'batch', 'filter', 'rejected', 'unchanged']) {
  test('W08-039/043/054–056: scan receipts belong to the dispatched devices and epochs · ' + change, () =>
    withWorkspaceFixture(async (ctx) => {
      const { page, deviceFilter, versions, a, targets, publish, sessionRow } = ctx
      page.setDefaultTimeout(8000)
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await page.getByRole('button', { name: /加载更多会话/ }).waitFor()
      const multiple = change === 'batch' || change === 'rejected'
      if (!multiple) await deviceFilter.selectOption('east')
      const requested = []
      const release = Promise.withResolvers()
      let retry = false
      await page.route('**/targets/*/scan', async (route) => {
        if (retry) return route.fallback()
        const request = route.request()
        const targetId = new URL(request.url()).pathname.split('/').at(-2)
        const epoch = versions[targetId].epoch
        requested.push([request.method(), targetId, request.postDataJSON()])
        // In a batch the first receipt has already succeeded before its target rotates.
        if (!multiple || targetId === 'west') await release.promise
        if (change === 'rejected' && targetId === 'west')
          return route.fulfill({ status: 403, json: { detail: '合成拒绝' } })
        return route.fulfill({
          json: { targetId, epoch, total: 2, added: 0, removed: 0, unreadable: 0 },
        })
      })
      const scan = page.getByRole('button', { name: '扫描会话', exact: true })
      const started = multiple
        ? Promise.all([
            page.waitForResponse('**/targets/east/scan'),
            page.waitForRequest('**/targets/west/scan'),
          ])
        : page.waitForRequest('**/targets/east/scan')
      let refreshed
      try {
        await scan.click()
        await started
        const busy = page.getByRole('button', { name: '扫描中', exact: true })
        assert.equal(await busy.isDisabled(), true)
        if (change === 'epoch' || change === 'batch') {
          versions.east.epoch = 'east-replacement'
          versions.east.revision++
          a.title = '新连接的活动目录'
          publish()
          await sessionRow(a.title).waitFor()
        }
        if (change === 'revoke') {
          targets.splice(
            targets.findIndex((target) => target.id === 'east'),
            1,
          )
          delete versions.east
          publish()
          await sessionRow('项目 A').waitFor({ state: 'detached' })
          await sessionRow('项目 B').waitFor()
        }
        if (change === 'filter') {
          await deviceFilter.selectOption('west')
          await sessionRow('项目 B').waitFor()
        }
        refreshed = page.waitForResponse('**/api/v2/targets')
      } finally {
        release.resolve()
      }
      assert.equal((await refreshed).status(), 200)
      const feedback = page.locator('.scan-notice.failed, .scan-complete').first()
      // The filter chooses the batch at dispatch. Changing the display alone
      // cannot invalidate a completed scan on a still-authorized device.
      const complete = change === 'unchanged' || change === 'filter'
      assert.equal(
        (await feedback.textContent()).trim(),
        complete ? '扫描完成' : '部分连接的扫描结果未确认，正在同步会话目录。',
      )
      const batch = multiple ? ['east', 'west'] : ['east']
      assert.deepEqual(
        requested.sort(),
        batch.map((id) => ['POST', id, {}]),
      )
      assert.equal(
        await deviceFilter.inputValue(),
        change === 'filter' ? 'west' : multiple || change === 'revoke' ? '' : 'east',
      )
      if (!complete) {
        retry = true
        await scan.click()
        await page.locator('.scan-complete').waitFor()
        assert.equal(await page.locator('.scan-notice.failed').count(), 0)
        const next = change === 'revoke' ? ['west'] : batch
        assert.deepEqual(
          ctx.scanWrites.sort(),
          next.map((id) => ctx.api + '/targets/' + id + '/scan'),
        )
      }
      assert.deepEqual(ctx.commandWrites, [])
      assert.deepEqual(ctx.lifecycleWrites, [])
    }),
  )
}

test('W08-035/056: a pending index read dispatched before target revocation receives 404', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, versions, targets, sessionRow } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await page.getByRole('button', { name: /加载更多会话/ }).waitFor()
    const pending = '**/targets/east/pending'
    const active = page.waitForResponse('**/targets/east/active-threads')
    const response = page.waitForResponse(pending)
    // Allow the parallel active read to succeed. Revoke east after the pending
    // request leaves the browser but before the fixture looks up its epoch.
    await page.route(
      pending,
      async (route) => {
        assert.equal(route.request().method(), 'GET')
        assert.equal((await active).status(), 200)
        const index = targets.findIndex((target) => target.id === 'east')
        assert.ok(index >= 0)
        targets.splice(index, 1)
        delete versions.east
        await route.fallback()
      },
      { times: 1 },
    )
    versions.west.epoch += '-next'
    ctx.publish()
    const refusal = await response
    assert.equal(refusal.status(), 404)
    const body = await refusal.json()
    assert.ok(!('epoch' in body) && !('items' in body))
    await sessionRow('项目 A').waitFor({ state: 'detached' })
    await sessionRow('辅助项目').waitFor({ state: 'detached' })
    await sessionRow('项目 B').waitFor()
    assert.deepEqual([ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites], [[], [], []])
  }))
