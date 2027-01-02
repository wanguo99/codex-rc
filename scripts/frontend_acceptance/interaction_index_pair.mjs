// Every affected GET has a real, successful response from the isolated service.
// Replace or delay only its delivery to this browser. Never submit the draft.
import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import { api, narrow, button, pair, check } from './registry_fixture.mjs'
import { client, ids, one, latest, completeIndex, until, stage } from './interaction_pair.mjs'

const busy = process.env.RC_TASK_SCENARIO === 'busy'
const plan = busy
  ? ['slot', 'slot', 'slot']
  : ['foreign', 'changed', 'offline', 'other', 'limited', 'timeout']
const draft = 'retain synthetic note'
const quiet = (p) => !ids.size && !p.outgoing.length && !p.writes.some((url) => url.endsWith('/responses'))

async function run(p) {
  const { page, dock, thread, epoch, device, target } = p
  await stage('retire')
  await completeIndex(p, (s) => !s.items.length)
  await dock.waitFor({ state: 'detached' })
  await stage('draft')
  const item = one((await latest(p, (r) => r.method === 'item/tool/requestUserInput')).pending)
  const matches = (data) =>
    data.complete &&
    data.targetId === target &&
    data.epoch === epoch &&
    one(data.items)?.threadId === thread &&
    one(one(data.items).pendingKeys) === item.key
  await completeIndex(p, matches)
  const field = dock.locator('.question input')
  const submit = button(dock, '提交答案')
  if (!(await field.isVisible())) await p.activate(dock.locator('.interaction-banner-main'))
  await field.fill(draft)
  await until(() => submit.isEnabled())
  const alert = page.getByRole('alert').filter({ hasText: '待处理列表未更新' })
  const ready = async (blocked) =>
    (await p.dot.isVisible()) &&
    (await field.isVisible()) &&
    (await field.inputValue()) === draft &&
    (await submit.isDisabled()) === blocked &&
    quiet(p)
  const notice = (text) => alert.filter({ hasText: 'alpha · 待处理列表未更新（' + text + '）' })
  const url = p.base + '/pending'
  const { reads, waitForRead } = await indexReads(page)
  const intercepted = async (route) => {
    const req = route.request()
    if (req.method() !== 'GET' || req.headers()['x-rc-device'] !== device) return route.abort()
    const name = plan[reads.length] ?? 'recovered'
    const entry = { name, verified: false, at: performance.now() }
    reads.push(entry)
    const response = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
    const real = await response.json()
    entry.verified = response.ok() && matches(real)
    if (name === 'foreign') await route.fulfill({ json: { ...real, epoch: 'fixture-elsewhere', items: [] } })
    else if (name === 'timeout') {
      await wait(6500)
      await route.fulfill({ response })
    } else if (name === 'recovered') await route.fulfill({ response })
    else {
      const status = { changed: 409, offline: 503, other: 422, limited: 429, slot: 429 }[name]
      await route.fulfill({
        status,
        headers: name === 'slot' ? { 'Retry-After': '1' } : {},
        json: name === 'offline' ? { code: 'TARGET_READ_UNAVAILABLE' } : { detail: 'index fixture' },
      })
    }
  }
  await page.route(url, intercepted)
  async function phase(index) {
    await waitForRead(index)
    assert.ok(reads[index].name === (plan[index] ?? 'recovered'))
  }
  await phase(0)
  await until(() => submit.isDisabled())
  if (busy) {
    check(
      'W18-796',
      (await ready(true)) && (await alert.count()) === 0 && reads.length === 1,
      '真实索引受控回送短等待限流，重试前保留红点和未提交答案并锁住提交',
    )
    await phase(2)
    const busyNotice = notice('设备读取繁忙，正在重试')
    await busyNotice.waitFor()
    check(
      'W18-801',
      (await ready(true)) &&
        (await busyNotice.count()) === 1 &&
        reads.slice(0, 3).every((r) => r.name === 'slot'),
      '连续受控短等待限流后在单台设备名旁显示读取繁忙，原草稿未清空',
    )
    check(
      'W18-807',
      reads.length === 3 && reads.slice(1).every((entry, i) => entry.at - reads[i].at >= 1000) && quiet(p),
      '受控 Retry-After 为一秒，同一设备的 H070 GET 在两个一秒间隔后分别重试一次，零写入',
    )
    await wait(1800)
    check(
      'W18-809',
      reads.length === 3 && (await busyNotice.isVisible()) && (await ready(true)),
      '受控三次短等待均失败，已报错，再过下一重试间隔仍未发第四次读取',
    )
  } else {
    check(
      'W18-795',
      (await ready(true)) && reads[0].name === 'foreign',
      '受控替换为其他代次的完整空索引，原题、红点、草稿保留，响应禁用',
    )
    check(
      'W18-797',
      (await alert.count()) === 0 && (await ready(true)) && reads.length === 1,
      '首个受控异常不清红点，不抢先显示累计故障警报',
    )
    await phase(1)
    const changed = notice('设备连接已变化')
    await changed.waitFor()
    check(
      'W18-798',
      (await alert.count()) === 1 && (await changed.isVisible()) && (await ready(true)),
      '第二次受控索引失败，按原设备显示单条警报，草稿和红点不丢失',
    )
    check(
      'W18-803',
      reads[1].name === 'changed' && (await changed.isVisible()) && (await ready(true)),
      '单台设备受控 409 显示连接已变化，未提交答案保持原值',
    )
    for (const [n, title, id] of [
      [2, '设备暂时无响应', 'W18-804'],
      [3, '读取失败，正在重试', 'W18-806'],
      [4, '请求频率过高，稍后重试', 'W18-802'],
    ]) {
      await phase(n)
      const warning = notice(title)
      await warning.waitFor()
      check(
        id,
        (await warning.count()) === 1 && (await ready(true)),
        '单台设备受控索引异常显示“' + title + '”，未提交答案保持原值',
      )
    }
    await wait(1750)
    check(
      'W18-808',
      reads.length === 5 && reads.at(-1).name === 'limited' && (await ready(true)),
      '受控 429 无等待提示，未在短等待窗口重试，保留红点和未提交答案',
    )
    await phase(5)
    const deadline = notice('读取超时，正在重试')
    await deadline.waitFor()
    check(
      'W18-805',
      performance.now() - reads[5].at > 5500 && (await deadline.count()) === 1 && (await ready(true)),
      '暂缓真实 H070 成功响应超过读取期限，单台设备显示超时，保留草稿和红点',
    )
  }
  await phase(plan.length)
  await until(() => submit.isEnabled())
  await completeIndex(p, matches)
  check(
    'W18-799',
    (await ready(false)) && !(await alert.count()) && reads.every((r) => r.verified),
    '受控故障后由正常轮询取回原作用域完整索引，旧警报撤下，原草稿可用，未提交',
  )
  await page.unroute(url, intercepted)
  await stage('end')
  await completeIndex(p, (s) => !s.items.length)
  await dock.waitFor({ state: 'detached' })
  check('FE7.index.end', quiet(p), '合成端主动取消，浏览器未答题或发起审批')
}
await pair(() => client(narrow, run))

// The 10 s catalog poll can follow a live refresh while the retry assertion is
// still observing its last 429. Hold only that poll's target list. A fourth
// H070 retry would still reach the original counter and fail W18-809.
async function indexReads(page) {
  const reads = []
  const release = Promise.withResolvers()
  if (busy)
    await page.route(api + 'targets', async (route) => {
      if (route.request().method() === 'GET' && reads.length >= plan.length) await release.promise
      await route.fallback()
    })
  async function waitForRead(index) {
    if (index === plan.length) release.resolve()
    await until(() => reads[index]?.verified)
  }
  return { reads, waitForRead }
}
