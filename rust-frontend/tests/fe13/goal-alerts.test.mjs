import assert from 'node:assert/strict'
import test from 'node:test'
import { panel } from '../tasks/panel.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })

const alerts = (page) => page.getByRole('alert').allTextContents()
async function recheck(page) {
  await page.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-restored')))
  await page.clock.runFor(500)
}

async function afterFailures(t) {
  const page = await panel(t, { section: 'goal' })
  page.setDefaultTimeout(6000)
  await page.clock.install()
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000))
  await page.evaluate(async () => {
    const { ApiError } = await import('/src/shared/requestFailure.ts')
    task.controlReads = 0
    task.props.adapter.readCommandControl = async () => {
      task.controlReads++
      throw new ApiError('暂停预检失败', 403)
    }
    task.current = (tokensUsed) => ({
      hasGoals: true,
      goal: { objective: '合成目标', revision: 'a'.repeat(64), status: 'active', tokensUsed, updatedAt: 1 },
    })
    await task.resolve(0, task.current(31))
  })
  await button(page, '暂停目标').click()
  await button(page, '确认暂停目标').click()
  await button(page, '取消').click()
  assert.deepEqual(await alerts(page), ['暂停预检失败'])
  await recheck(page)
  await page.evaluate(async () => {
    const { ApiError } = await import('/src/shared/requestFailure.ts')
    task.reads[1].reject(new ApiError('详情读取失败', 403))
    await window.Vue.nextTick()
  })
  await page.getByText('详情读取失败', { exact: true }).waitFor()
  assert.equal(await page.locator('.progress-body dd').count(), 0)
  return page
}

test('FE13 W19-700 a quiet recovery clears only the read error until an explicit refresh', async (t) => {
  const page = await afterFailures(t)
  await recheck(page)
  await page.evaluate(() => task.resolve(2, task.current(57)))
  assert.equal(await page.locator('.progress-body dd').first().innerText(), '57')
  assert.deepEqual(await alerts(page), ['暂停预检失败'])
  await button(page, '刷新').click()
  assert.deepEqual(await alerts(page), ['暂停预检失败'])
  await page.evaluate(() => task.reject(3, '本次刷新失败'))
  assert.deepEqual(await alerts(page), ['本次刷新失败'])
  await recheck(page)
  await page.evaluate(() => task.resolve(4, task.current(70)))
  assert.deepEqual(await alerts(page), ['暂停预检失败'])
  await button(page, '刷新').click()
  await page.evaluate(() => task.resolve(5, task.current(81)))
  assert.deepEqual(await alerts(page), [])
  assert.equal(await page.locator('.progress-body dd').first().innerText(), '81')
  assert.deepEqual(await page.evaluate(() => [task.controlReads, task.reads.length, task.writes]), [1, 6, []])
})

test('FE13 W19-700 a new operation retires the earlier alert at preflight', async (t) => {
  const page = await afterFailures(t)
  await recheck(page)
  await page.evaluate(() => task.resolve(2, task.current(57)))
  assert.deepEqual(await alerts(page), ['暂停预检失败'])
  await page.evaluate(() => {
    task.props.adapter.readCommandControl = () =>
      new Promise((_, reject) => {
        task.controlReads++
        task.finish = () => reject(new Error('新操作未执行'))
      })
  })
  await button(page, '暂停目标').click()
  await button(page, '确认暂停目标').click()
  assert.deepEqual(await alerts(page), [])
  await page.evaluate(() => task.finish())
  await button(page, '取消').click()
  await recheck(page)
  await page.evaluate(() => task.resolve(3, task.current(81)))
  assert.deepEqual(await alerts(page), ['新操作未执行'])
  assert.deepEqual(await page.evaluate(() => [task.controlReads, task.writes]), [2, []])
})

for (const change of [
  'revision',
  'updatedAt',
  'unverifiable',
  'no timestamp',
  'status',
  'attachment',
  'removed',
  'thread revision',
]) {
  test('FE13 W19-700 no operation alert returns with a different goal · ' + change, async (t) => {
    const page = await afterFailures(t)
    if (change === 'thread revision') {
      await page.evaluate(() => task.update({ goalRevision: 2 }))
      await page.clock.runFor(500)
    } else await recheck(page)
    await page.evaluate(async (change) => {
      const next = task.current(57)
      if (change === 'revision') next.goal.revision = 'b'.repeat(64)
      if (change === 'updatedAt') next.goal.updatedAt++
      if (change === 'unverifiable') next.goal.revision = null
      if (change === 'no timestamp') next.goal.updatedAt = null
      if (change === 'status') next.goal.status = 'paused'
      if (change === 'attachment') next.goal.attachment = 'unavailable'
      if (change === 'removed') next.goal = null
      await task.resolve(2, next)
    }, change)
    if (change === 'removed') assert.ok(await button(page, '创建目标').isVisible())
    else assert.equal(await page.locator('.progress-body dd').first().innerText(), '57')
    assert.deepEqual(await alerts(page), [])
    assert.deepEqual(await page.evaluate(() => task.writes), [])
  })
}

for (const change of ['target', 'epoch', 'threadId', 'identity', 'detached', 'unmounted']) {
  test('FE13 W19-700 late private errors are discarded after invalidation · ' + change, async (t) => {
    const page = await afterFailures(t)
    await recheck(page)
    const result = await page.evaluate(async (change) => {
      const { props } = task
      if (change === 'identity') props.current = () => false
      else if (change === 'unmounted') task.app.unmount()
      else if (change === 'detached') await task.update({ attached: false })
      else props.scope[change] = 'other'
      await window.Vue.nextTick()
      const visible = [...document.querySelectorAll('[role=alert]')].map((el) => el.textContent)
      if (change === 'identity') {
        props.current = () => true
        await window.Vue.nextTick()
      }
      await task.reject(2, '过期详情错误')
      return [visible, task.reads[2].signal.aborted, task.writes]
    }, change)
    assert.deepEqual(await alerts(page), [])
    assert.deepEqual(result, [[], true, []])
  })
}
