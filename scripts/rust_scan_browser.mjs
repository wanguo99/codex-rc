// F09-011 / 018. Exercise the original workspace with synthetic route
// responses. Hold both requests to distinguish fan-out from a serial scan.
import assert from 'node:assert/strict'
import test from 'node:test'
import { loggedIn } from '../frontend/tests/workspace/logged-in.mjs'

test('two online scans overlap, report partial failure and respect filtered and archived views', async () => {
  await loggedIn(async ({ page, versions, deviceFilter, statusFilter, sessionRow }) => {
    page.setDefaultTimeout(8000)
    let release
    const gate = new Promise((done) => {
      release = done
    })
    const scans = []
    await page.route('**/targets/*/scan', async (route) => {
      const request = route.request()
      assert.equal(request.method(), 'POST')
      assert.deepEqual(request.postDataJSON(), {})
      const targetId = new URL(request.url()).pathname.split('/').at(-2)
      scans.push(targetId)
      await gate
      if (targetId === 'east') {
        return route.fulfill({ status: 503, json: { code: 'TARGET_READ_UNAVAILABLE' } })
      }
      return route.fulfill({
        json: { targetId, epoch: versions[targetId].epoch, total: 2, added: 0, removed: 0, unreadable: 0 },
      })
    })
    const scan = page.getByRole('button', { name: '扫描会话', exact: true })
    try {
      await scan.click()
      await page.getByRole('button', { name: '扫描中', disabled: true }).waitFor()
      const deadline = Date.now() + 3000
      while (scans.length < 2 && Date.now() < deadline) await page.waitForTimeout(20)
      assert.deepEqual([...scans].sort(), ['east', 'west'])
    } finally {
      release()
    }
    await page.getByText('部分连接的扫描结果未确认，正在同步会话目录。').waitFor()
    await sessionRow('项目 B').waitFor()
    await deviceFilter.selectOption('west')
    await scan.click()
    await page.getByText('扫描完成', { exact: true }).waitFor()
    assert.deepEqual(scans.slice(2), ['west'])
    await statusFilter.selectOption('archived')
    const refresh = page.getByRole('button', { name: '刷新历史', exact: true, disabled: false })
    await refresh.waitFor()
    const reply = page.waitForResponse(
      (r) => r.request().method() === 'GET' && new URL(r.url()).searchParams.get('archived') === 'true',
    )
    await refresh.click()
    await reply
    assert.equal(scans.length, 3)
  })
})
