// Every read reaches the paired service. Restriction, missing and timeout
// branches explicitly change only delivery to this single browser page.
// The final 401 is real, after clearing this disposable context's cookies.
import assert from 'node:assert/strict'
import { api, auth, button, fixture, pair, check } from './registry_fixture.mjs'
import { connections, hidden, list, once } from './ssh_detail.mjs'
const policy = api + 'enrollment-policy'
const pending = api + 'environment-requests'
const approved = api + 'approved-bindings'
const combined = [list, policy, pending, approved]

async function install(page) {
  await page.evaluate(() => {
    window.delivery = { deadlines: 0, expired: 0 }
    const timer = AbortSignal.timeout
    const send = window.fetch
    window.addEventListener('codex-rc:auth-expired', () => window.delivery.expired++)
    AbortSignal.timeout = (ms) => {
      if (ms !== 15000) return timer.call(AbortSignal, ms)
      const current = window.delivery
      current.deadlines++
      if (current.rule !== 'deadline') return timer.call(AbortSignal, ms)
      const control = new AbortController()
      current.expire = () => control.abort()
      return control.signal
    }
    window.fetch = async function (input, options) {
      const state = window.delivery
      const url = new URL(input, location.href)
      if (options?.method !== 'GET' || url.origin !== location.origin || url.href !== state.url || state.used)
        return send.call(this, input, options)
      state.used = true
      async function pause() {
        state.paused = true
        await new Promise((release) => (state.release = release))
      }
      if (state.rule === 'expired') await pause()
      const response = await send.call(this, input, options)
      state.actual = response.status
      if (['deadline', 'hold'].includes(state.rule)) await pause()
      state.aborted = options.signal.aborted
      state.done = true
      if (state.aborted) throw options.signal.reason
      if (!response.ok) return response
      if (typeof state.rule === 'number')
        return Response.json({ detail: '合成接收错误 ' + state.rule }, { status: state.rule })
      if (state.rule === 'empty') return Response.json({ items: [] })
      return response
    }
  })
}

async function run(page, writes, activate) {
  const { who, targets, panel } = await connections(page, activate)
  const [{ card }] = targets
  await page.locator('.thread-row').first().waitFor()
  const error = panel.locator('.management-content > p.error')
  const refresh = button(panel, '刷新连接列表')
  const read = () => activate(refresh)
  const add = button(panel, '添加 Codex 设备')
  async function open() {
    await activate(button(page, '展开导航侧栏'))
    await activate(button(page, '连接管理'))
  }
  const events = []
  page.on('request', (r) => {
    if (combined.includes(r.url()) && r.method() === 'GET') events.push(r.url())
  })
  await install(page)
  async function deliver(url, rule, dispatch = read, during = null) {
    events.length = 0
    await page.evaluate(
      ({ url, rule }) => {
        window.delivery = { url, rule, deadlines: 0, expired: 0 }
      },
      { url, rule },
    )
    await dispatch()
    if (during) {
      await page.waitForFunction(() => window.delivery.paused)
      await during()
      await page.evaluate(() => {
        const x = window.delivery
        x.expire?.()
        x.release()
      })
    }
    await page.waitForFunction(() => window.delivery.done)
    const data = await page.evaluate(() => {
      const { deadlines, actual, aborted } = window.delivery
      return { deadlines, actual, aborted }
    })
    assert.equal(data.actual, rule === 'expired' ? 401 : 200)
    assert.equal(data.aborted, rule === 'deadline' || rule === 'hold')
    if (rule !== 'expired' && rule !== 'hold') {
      await page.waitForFunction(
        () => document.querySelector('button[aria-label="刷新连接列表"]')?.disabled === false,
      )
      assert.ok(combined.every((u) => events.includes(u)))
    }
    return data
  }

  await deliver(policy, 403, open)
  await error.getByText('合成接收错误 403', { exact: true }).waitFor()
  check(
    'W06-003',
    (await card.isVisible()) && (await panel.isVisible()) && writes.length === 1,
    '手机导航展开连接管理并读取当前所有者的设备与登记策略，只有登录写入',
  )
  check(
    'W05-074',
    await add.isDisabled(),
    '三项读取均发送，受控交付策略拒绝后管理面板显示错误，新增入口不可用',
  )
  await deliver(policy, 404)
  await page.waitForFunction(() => window.delivery.deadlines >= 2)
  check(
    'W05-075',
    events.filter((u) => u === list).length >= 2 && !(await error.count()) && (await add.isDisabled()),
    '受控登记策略 404 通知目录重查，重新分配截止信号并请求清单，无旧策略时保持禁用',
  )
  await deliver(policy, 'pass')
  await panel.getByRole('heading', { name: 'SSH 连接', exact: true }).waitFor()
  check('W05-077', (await add.isEnabled()) && !(await error.count()), '重读策略和待办成功后重新开放新增连接')
  await deliver(policy, 403)
  await error.waitFor()
  check(
    'W05-101',
    (await add.isEnabled()) && (await error.innerText()).includes('403') && (await card.isVisible()),
    '已有有效策略时再次受控拒绝，保留新增入口与现有目标，在面板反馈失败',
  )
  for (const [status, id] of [
    [422, 'W06-161'],
    [403, 'W06-162'],
    [404, 'W06-163'],
  ]) {
    const result = await deliver(list, status)
    await error.waitFor()
    const retained = status === 422
    check(
      id,
      (await card.isVisible()) === retained &&
        (await error.innerText()).includes(String(status)) &&
        result.deadlines === 1 &&
        (await refresh.isEnabled()),
      '服务返回真实清单，浏览器受控接收 ' +
        status +
        '，' +
        (retained ? '原卡片保留' : '本面板目标清空') +
        '且提示错误，不触发额外目录重查',
    )
    await deliver(list, 'pass')
    await card.waitFor()
  }
  const late = await deliver(list, 'deadline', read, async () => {
    await panel.getByText('正在读取…', { exact: true }).waitFor()
    assert.ok(await refresh.isDisabled())
  })
  check(
    'W06-158',
    late.deadlines === 1 && late.aborted && (await card.isVisible()) && !(await error.count()),
    '服务清单到达后受控触发 15 秒截止，原卡片保留，刷新解锁，不报告普通错误',
  )
  const empty = await deliver(list, 'empty')
  await hidden(card)
  check(
    'W06-159',
    empty.deadlines === 1 && !empty.aborted && (await add.isEnabled()),
    '重试重新分配截止信号并读取三项登记信息，仅对浏览器交付空列表后移除旧卡片',
  )
  await deliver(list, 'pass')
  await card.waitFor()
  const canceled = await deliver(list, 'hold', read, async () => {
    await activate(button(panel, '关闭管理面板'))
    await hidden(panel)
  })
  check(
    'W06-160',
    canceled.aborted && !(await panel.count()) && writes.length === 1,
    '持有已到达的清单直到关闭管理面板，旧读取已中止，迟到内容未重新挂载',
  )
  const [denied, session] = await Promise.all([
    once(page, policy),
    once(page, auth + 'session'),
    deliver(policy, 'expired', open, async () => {
      await card.waitFor()
      await page.context().clearCookies()
    }),
  ])
  await button(page, '登录').waitFor()
  check(
    'W05-076',
    denied.status() === 401 &&
      (await denied.request().headerValue('x-rc-device')) === who.deviceId &&
      session.ok() &&
      !(await session.json()).authenticated &&
      (await page.evaluate(() => window.delivery.expired)) === 1 &&
      !(await panel.count()),
    '只清除本次浏览器的临时 Cookie，服务真实登记策略 401，身份协调器复核后清空面板并返回登录',
  )
}
await pair(() => fixture(true, run))
