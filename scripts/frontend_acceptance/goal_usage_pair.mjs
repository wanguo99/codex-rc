import { task, goals, scope, python, exact, ids } from './task_fixture_pair.mjs'
import { button, check } from './registry_fixture.mjs'

await task(async (page, activate) => {
  const result = await goals(page, activate)
  if (!python) return
  const { view, goal } = result
  const { path, epoch, id, target } = scope
  const url = path + '/details?section=goal'
  const usage = view.locator('.progress-body dd').first()
  const visible = (state) =>
    page.evaluate((value) => {
      Object.defineProperty(document, 'visibilityState', { configurable: true, value })
      Object.defineProperty(document, 'hidden', { configurable: true, value: value === 'hidden' })
      document.dispatchEvent(new Event('visibilitychange'))
    }, state)
  const restored = () =>
    page.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-restored')))
  const release = Promise.withResolvers()
  const pending = Promise.withResolvers()
  let count = 0
  await page.route(url, async (route) => {
    count++
    if (count > 1) return route.continue()
    const response = await route.fetch()
    const data = await response.json()
    pending.resolve(
      response.ok() &&
        data.epoch === epoch &&
        data.targetId === target &&
        data.threadId === id &&
        data.goal.goal.tokensUsed === 31,
    )
    await release.promise
    await route.fulfill({ status: 403, json: { detail: '合成目标读取故障' } })
  })
  await exact(view, '合成初始目标').waitFor()
  try {
    await restored()
    await visibleAfterRequest()
  } finally {
    release.resolve()
  }
  async function visibleAfterRequest() {
    const valid = await Promise.race([pending.promise, page.waitForTimeout(8000).then(() => false)])
    await visible('hidden')
    check(
      'FE8.usage.wait',
      valid && goal.goal.tokensUsed === 31 && (await usage.innerText()) === '31',
      '真实服务首次静默查询已成功，浏览器暂缓交付，切后台前保留原用量',
    )
  }
  const error = view.getByRole('alert').filter({ hasText: '合成目标读取故障' })
  await error.waitFor()
  await page.waitForTimeout(650)
  check(
    'FE8.usage.hidden',
    count === 1 && !(await usage.count()) && !(await exact(view, '合成初始目标').count()),
    '在浏览器端将第二次成功响应改为 403，旧目标与用量清除，隐藏期间无后续读取',
  )
  const [current] = await Promise.all([page.waitForResponse(url), visible('visible')])
  const data = await current.json()
  await exact(view, '合成刷新目标').waitFor()
  check(
    'W19-700',
    count === 2 &&
      current.ok() &&
      data.targetId === target &&
      data.threadId === id &&
      data.epoch === epoch &&
      data.goal.goal.tokensUsed === 57 &&
      (await usage.innerText()) === '57' &&
      !(await error.count()),
    '前台自动复查读取 57 和新目标，清除上一次静默读取的错误提示',
  )
  await activate(button(view, '暂停目标'))
  const control = path + '/control'
  let scoped = false
  await page.route(
    control,
    async (route) => {
      const response = await route.fetch()
      const latest = await response.json()
      scoped =
        response.ok() && latest.targetId === target && latest.epoch === epoch && latest.thread.id === id
      await route.fulfill({ status: 403, json: { detail: '合成目标读取故障' } })
    },
    { times: 1 },
  )
  const [blocked] = await Promise.all([page.waitForResponse(control), activate(button(view, '确认暂停目标'))])
  await error.waitFor()
  await activate(button(view, '取消'))
  const [again] = await Promise.all([page.waitForResponse(url), restored()])
  await exact(view, '81').waitFor()
  check(
    'W19-700.action',
    scoped &&
      blocked.status() === 403 &&
      again.ok() &&
      count === 3 &&
      (await again.json()).goal.goal.tokensUsed === 81 &&
      (await usage.innerText()) === '81' &&
      (await error.isVisible()) &&
      !ids.length,
    '对暂停预检受控交付同文案 403，下一次静默复查读到 81，仍保留该操作错误，没有提交暂停写入',
  )
  const [manual] = await Promise.all([page.waitForResponse(url), activate(button(view, '刷新'))])
  await error.waitFor({ state: 'detached' })
  check(
    'W19-700.manual',
    manual.ok() && count === 4 && !(await error.count()) && !ids.length,
    '手动刷新成功清除错误，整个过程无目标写入',
  )
})
