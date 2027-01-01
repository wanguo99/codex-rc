import assert from 'node:assert/strict'
import test from 'node:test'
import { button, current, open, receipt, view, visible, workspace } from './update-fixture.mjs'

const update = (socket) => socket.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
const restart = (socket) => socket.close({ code: 1012 })
const restarting = '正在重启服务，等待连接…'
const switching = '服务更新中，正在自动重连…'
const reboot = '服务重启中，正在自动重连…'
const restoring = '正在恢复连接…'
const notice = (page) => page.locator('.service-notice')
const text = (page, value) => visible(notice(page).filter({ hasText: value }))

for (const [id, interrupt, message] of [
  ['W24-713', update, switching],
  ['W24-714', restart, reboot],
]) {
  test(id + ' active install owns the planned interruption until minimized', async () => {
    let hold = false
    const active = { ...view, operationId: current, state: 'verifying' }
    await workspace(
      async ({ page, controls, model, progress, writes }) => {
        await visible(progress.getByText('正在校验更新包'))
        assert.equal(await receipt(page), current)
        await button(page, /用户账户菜单/).click()
        await page.getByRole('menuitem', { name: '用户资料', exact: true }).click()
        await visible(page.getByRole('dialog', { name: '用户资料' }))
        assert.equal(await progress.count(), 0)
        await button(page, '关闭用户资料').click()
        await visible(progress)
        const dialog = await open(page)
        hold = true
        await interrupt(controls.eventSocket)
        await visible(progress.getByText(restarting))
        assert.equal(await notice(page).count(), 0)
        await button(progress, '收起更新进度').click()
        await text(page, message)
        assert.equal(await receipt(page), current)
        await button(dialog, '更新中').click()
        await visible(progress.getByText(restarting))
        assert.equal(await notice(page).count(), 0)
        model.reply = () => ({ json: { ...active, state: 'interrupted' } })
        await visible(progress.getByText('更新中断，请核对服务版本'))
        assert.equal(await progress.locator('progress').count(), 0)
        assert.equal(await receipt(page), null)
        assert.deepEqual(writes(), [])
      },
      { initial: active, holdVersions: () => hold },
    )
  })
}

// Capture the three notice delays without changing socket retries, API deadlines or event dispatch.
async function holdNoticeTimers(page) {
  await page.evaluate(() => {
    const schedule = window.setTimeout.bind(window)
    const cancel = window.clearTimeout.bind(window)
    const timers = new Map()
    window.setTimeout = (callback, delay, ...args) => {
      if (![700, 2400, 45000].includes(delay)) return schedule(callback, delay, ...args)
      const id = schedule(() => {}, 90000)
      timers.set(id, { delay, run: () => callback(...args) })
      return id
    }
    window.clearTimeout = (id) => {
      timers.delete(id)
      cancel(id)
    }
    window.noticeTimers = {
      count: (delay) => [...timers.values()].filter((x) => x.delay === delay).length,
      run(delay) {
        for (const [id, job] of timers) {
          if (job.delay !== delay) continue
          window.clearTimeout(id)
          job.run()
          return true
        }
        return false
      },
    }
  })
}

test('W22-129..134 planned restart, network delay, downgrade and timely recovery', async () => {
  let hold = false
  await workspace(
    async ({ page, controls, publish, sessionRow, writes, commandWrites }) => {
      await sessionRow('项目 A').click()
      const editor = page.getByLabel('会话消息输入', { exact: true })
      await editor.fill('未发送的合成草稿')
      await holdNoticeTimers(page)
      const count = (ms) => page.evaluate((ms) => window.noticeTimers.count(ms), ms)
      const advance = async (ms) =>
        assert.equal(await page.evaluate((ms) => window.noticeTimers.run(ms), ms), true)
      const replacement = async (old) => {
        await page.evaluate(() => window.dispatchEvent(new Event('online')))
        const deadline = Date.now() + 5000
        while (controls.eventSocket === old && Date.now() < deadline) await page.waitForTimeout(25)
        assert.notEqual(controls.eventSocket, old)
        return controls.eventSocket
      }
      const focused = () => editor.evaluate((el) => el === document.activeElement)
      const banner = notice(page)
      hold = true
      const first = controls.eventSocket
      await first.close({ code: 1001 })
      await page.waitForFunction(() => window.noticeTimers.count(700) === 1)
      assert.equal(await banner.count(), 0)
      await advance(700)
      await text(page, restoring)
      assert.ok(await focused())
      assert.deepEqual(
        await banner.evaluate((el) => [
          el.getAttribute('role'),
          el.getAttribute('aria-live'),
          el.getAttribute('aria-atomic'),
          getComputedStyle(el).pointerEvents,
        ]),
        ['status', 'polite', 'true', 'none'],
      )
      const second = await replacement(first)
      await restart(second)
      const third = await replacement(second)
      assert.equal(await banner.textContent(), restoring)
      update(third)
      await text(page, switching)
      assert.equal(await count(45000), 1)
      await advance(45000)
      await text(page, restoring)
      await replacement(third)
      publish()
      await banner.waitFor({ state: 'detached' })
      assert.equal(await count(2400), 0)
      const fourth = controls.eventSocket
      await restart(fourth)
      await text(page, reboot)
      assert.equal(await count(45000), 1)
      await replacement(fourth)
      publish()
      await text(page, '服务已恢复，已自动重连')
      assert.equal(await count(45000), 0)
      assert.equal(await count(2400), 1)
      await advance(2400)
      await banner.waitFor({ state: 'detached' })
      assert.ok(await focused())
      assert.equal(await editor.inputValue(), '未发送的合成草稿')
      assert.deepEqual(writes(), [])
      assert.deepEqual(commandWrites, [])
    },
    { holdVersions: () => hold },
  )
})
