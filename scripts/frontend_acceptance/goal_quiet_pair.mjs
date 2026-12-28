import assert from 'node:assert/strict'
import { button, field, check } from './registry_fixture.mjs'
import { task, goals, python, scope, exact, ids } from './task_fixture_pair.mjs'

await task(async (page, activate) => {
  if (!python) return goals(page, activate)
  const { path, id, target, epoch } = scope
  const url = path + '/details?section=goal'
  let total = 0,
    aborted = 0
  const gates = new Map(
    [1, 6, 8].map((n) => [n, { ready: Promise.withResolvers(), release: Promise.withResolvers() }]),
  )
  const injected = new Map([
    [10, 200],
    [11, 429],
    [12, 503],
    [13, 403],
  ])
  const delivered = []
  page.on('requestfailed', (request) => {
    if (request.url() === url) aborted++
  })
  await page.route(url, async (route) => {
    if (route.request().method() !== 'GET') return route.fallback()
    const n = ++total
    const response = await route.fetch({ maxRedirects: 0 })
    const data = await response.json()
    const snapshot = data.goal?.goal
    if (
      response.ok() &&
      data.epoch === epoch &&
      data.threadId === id &&
      data.targetId === target &&
      snapshot?.tokensUsed === 100 + n &&
      snapshot.timeUsedSeconds === n
    )
      delivered.push(n)
    const gate = gates.get(n)
    if (gate) {
      gate.ready.resolve()
      await gate.release.promise
    }
    if (n === 10) {
      delete data.goal
      return route.fulfill({ response, json: data })
    }
    if (n === 12)
      return route.fulfill({ status: 503, json: { detail: '合成读取限制', code: 'TARGET_READ_UNAVAILABLE' } })
    if (injected.has(n)) return route.fulfill({ status: injected.get(n), json: { detail: '合成读取限制' } })
    await route.fulfill({ response })
  })
  const wait = (ms) => page.waitForTimeout(ms)
  const ready = async (n) =>
    Promise.race([gates.get(n).ready.promise, wait(9000).then(() => assert.fail('missing held read'))])
  const release = (n) => gates.get(n).release.resolve()
  const visible = (state) =>
    page.evaluate((value) => {
      Object.defineProperty(document, 'visibilityState', { value, configurable: true })
      Object.defineProperty(document, 'hidden', { value: value === 'hidden', configurable: true })
      document.dispatchEvent(new Event('visibilitychange'))
    }, state)
  const restore = () =>
    page.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-restored')))
  const once = async (trigger) => {
    const [response] = await Promise.all([page.waitForResponse(url), trigger()])
    const status = response.status()
    const data = await response.json()
    return { status, data }
  }
  const opening = goals(page, activate)
  let initial
  try {
    await ready(1)
    await visible('hidden')
    await visible('visible')
    await wait(650)
    initial = total === 1 && !aborted
  } finally {
    release(1)
  }
  const { view, goal } = await opening
  const usage = view.locator('.progress-body dd').first()
  const text = exact(view, '合成统计目标')
  const edit = button(view, '重新制定目标')
  const refresh = button(view, '刷新')
  const input = field(view, '目标内容')
  const alert = view.getByRole('alert')
  const value = async (n) =>
    (await usage.innerText()) === String(100 + n) && delivered.length === n && total === n
  const see = (n) => exact(view, String(100 + n)).waitFor()
  await see(2)
  check(
    'W19-603',
    initial && goal.goal.status === 'paused' && goal.goal.tokensUsed === 101 && (await value(2)) && !aborted,
    '首次真实读取已返回但暂缓交付，前后台切换超过一个合并周期不抢占，完成后再读一次',
  )
  await visible('hidden')
  const resumed = await once(() => visible('visible'))
  await see(3)
  check(
    'W19-596',
    resumed.status === 200 &&
      resumed.data.goal.goal.status === 'active' &&
      resumed.data.goal.goal.updatedAt === 101 &&
      (await value(3)) &&
      (await button(view, '暂停目标').isEnabled()),
    '从暂停目标模拟回前台，真实详情发现同一目标已经恢复且用量增加',
  )
  const recent = await once(async () => {
    for (let i = 0; i < 3; i++) await restore()
  })
  await see(4)
  await wait(610)
  check(
    'W19-597',
    recent.status === 200 &&
      recent.data.goal.goal.revision === resumed.data.goal.goal.revision &&
      (await value(4)),
    '连续三次读连接恢复通知，仅增加一次真实详情读取，同修订更新用量',
  )
  const burst = await once(async () => {
    await visible('hidden')
    await visible('visible')
    await restore()
    await wait(100)
    await restore()
  })
  await see(5)
  await wait(610)
  check(
    'W19-604',
    burst.status === 200 && (await value(5)) && !aborted,
    '前台和多次恢复信号在合并窗口内只产生一次补读，后续一个周期未重复',
  )
  try {
    await restore()
    await ready(6)
    check(
      'W19-606',
      total === 6 &&
        (await usage.innerText()) === '105' &&
        (await refresh.isEnabled()) &&
        (await edit.isEnabled()),
      '静默读已到达服务，结果尚未交付时保留原统计、刷新和编辑入口',
    )
    await activate(edit)
    await input.fill('合成未提交编辑')
  } finally {
    release(6)
  }
  await wait(620)
  check(
    'W19-607',
    total === 6 &&
      aborted === 1 &&
      (await input.inputValue()) === '合成未提交编辑' &&
      !(await alert.count()) &&
      !ids.length,
    '开始编辑中止静默请求，浏览器记录一次请求失败，迟到结果未替换输入或触发写入',
  )
  const cancelled = await once(() => activate(button(view, '取消')))
  await see(7)
  check(
    'W19-609',
    cancelled.status === 200 &&
      (await value(7)) &&
      !(await input.count()) &&
      (await text.isVisible()) &&
      !ids.length,
    '取消编辑后补读第七份原生统计，未提交或沿用已取消的内容',
  )
  const hidden = await once(async () => {
    try {
      await restore()
      await ready(8)
      await visible('hidden')
    } finally {
      release(8)
    }
  })
  await wait(620)
  check(
    'W19-613',
    hidden.status === 200 &&
      hidden.data.goal.goal.tokensUsed === 108 &&
      total === 8 &&
      (await usage.innerText()) === '107' &&
      (await text.count()) === 1,
    '静默读在后台收到真实成功结果，保留前一份 107，未套用新值 108',
  )
  await once(() => visible('visible'))
  await see(9)
  const intact = async (n) =>
    total === n &&
    delivered.length === n &&
    (await usage.innerText()) === '109' &&
    (await text.isVisible()) &&
    !(await alert.count()) &&
    (await edit.isEnabled())
  const missing = await once(restore)
  await wait(210)
  check(
    'W19-615',
    missing.status === 200 && !('goal' in missing.data) && (await intact(10)),
    '仅在浏览器移除第十份真实成功结果的外层 goal 分区，仍可编辑原目标，保留用量',
  )
  const limited = await once(restore)
  await wait(210)
  const limitOk = limited.status === 429 && (await intact(11))
  const unavailable = await once(restore)
  await wait(210)
  check(
    'W19-616',
    limitOk && unavailable.status === 503 && (await intact(12)),
    '分别把真实读取改为浏览器侧 429 和目标级 TARGET_READ_UNAVAILABLE 503，均不清空旧值或显示错误',
  )
  const denied = await once(restore)
  await alert.filter({ hasText: '合成读取限制' }).waitFor()
  check(
    'W19-617',
    denied.status === 403 &&
      total === 13 &&
      delivered.length === 13 &&
      !(await text.count()) &&
      !(await usage.count()) &&
      !(await edit.count()) &&
      !ids.length,
    '仅在浏览器侧把成功读取改为 403，清空正文、统计及编辑入口并显示拒绝，未发写入',
  )
})
