import { assert, button, shell, test } from './harness.mjs'
import { phone, tick, workbench } from './workbench.mjs'

const ticket = 'z'.repeat(32)
const path = '/api/v2/notifications/open/'
const notify = (p, value = ticket, type = 'rc-open-notice') =>
  p.evaluate(
    ([type, ticket]) => {
      navigator.serviceWorker.dispatchEvent(new MessageEvent('message', { data: { type, ticket } }))
    },
    [type, value],
  )
const chat = (p, title) => p.locator('.chat-heading').getByText(title, { exact: true })
const link = (p, body, code = ticket) => p.route('**' + path + code, (r) => r.fulfill({ json: body }))
const viaNotice = async (p, id = ticket) => {
  const response = p.waitForResponse((r) => r.url().endsWith(path + id))
  await notify(p, id)
  await response
  await tick(p)
}

test('运行窗口收到地址片段跳转，保留查询串、清除票据，用当前设备身份复核再切换目标', () =>
  workbench(async ({ page: p, open }) => {
    await open()
    const reads = []
    await p.route('**' + path + ticket, (r) => {
      const headers = r.request().headers()
      reads.push([headers['x-rc-device'], headers['x-rc-notification-check']])
      return r.fulfill({ json: { target: 'west', thread: 'shared' } })
    })
    await p.evaluate((ticket) => {
      history.replaceState(history.state, '', '/?from=test')
      location.hash = 'notice=' + ticket
    }, ticket)
    // CHECK notify-panel-hash
    await chat(p, '项目 B').waitFor()
    assert.equal(new URL(p.url()).hash, '')
    assert.equal(new URL(p.url()).search, '?from=test')
    assert.deepEqual(reads, [['fixture-device', undefined]])
  }))

test('手机已选中会话退到列表，收到同一通知时重开阅读视图并保留输入', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    await open()
    await input.fill('合成草稿')
    await button(p, '返回会话列表').tap()
    await p.locator('.thread-row').first().waitFor()
    await link(p, { target: 'east', thread: 'shared' })
    await viaNotice(p)
    // CHECK notify-panel-same-mobile
    await chat(p, '项目 A').waitFor()
    assert.equal(await input.inputValue(), '合成草稿')
    assert.deepEqual(commandWrites, [])
  }, phone))

test('跨目标点击先退出状态过滤、清空检索并以目标和线程共同定位，不按裸 ID 打开', () =>
  workbench(async ({ page: p, open, statusFilter, deviceFilter }) => {
    await open()
    await statusFilter.selectOption('attention')
    await button(p, '搜索会话').click()
    const search = p.getByRole('textbox', { name: '搜索会话', exact: true })
    const lookup = p.waitForRequest((r) => new URL(r.url()).searchParams.get('search') === '辅助')
    await search.fill('辅助')
    await lookup
    await link(p, { target: 'west', thread: 'shared' })
    await viaNotice(p)
    // CHECK notify-panel-switch
    await chat(p, '项目 B').waitFor()
    assert.equal(await deviceFilter.inputValue(), 'west')
    assert.equal(await search.inputValue(), '')
  }))

test('主线仍识别首次载入的目标和线程定位片段，并清除历史记录中的片段', () =>
  workbench(async ({ page: p, origin, deviceFilter }) => {
    let tickets = 0
    await p.route('**' + path + '*', (r) => {
      tickets++
      return r.fulfill({ status: 404, json: {} })
    })
    await p.goto(origin + '/?from=public#target=east&thread=auxiliary-id')
    // CHECK notify-panel-direct-link
    await chat(p, '辅助项目').waitFor()
    assert.equal(new URL(p.url()).hash, '')
    assert.equal(await deviceFilter.inputValue(), 'east')
    await p.goto(origin + '/?from=target#target=west')
    // CHECK notify-panel-target-link
    await p.waitForFunction(() => document.querySelector('[aria-label="筛选值"]')?.value === 'west')
    assert.equal(new URL(p.url()).hash, '')
    assert.equal(tickets, 0)
    await p.evaluate(() => {
      location.hash = 'target=east&thread=shared'
    })
    await tick(p)
    // CHECK notify-panel-live-direct
    assert.equal(await deviceFilter.inputValue(), 'west')
  }))

test('未加载历史、缺失线程和过长线程只定位设备，不读取私有历史或自动恢复', () =>
  workbench(async ({ page: p, deviceFilter, commandWrites }) => {
    const attempts = []
    p.on('request', (r) => {
      if (/\/(?:resume|transcript)(?:\?|$)/.test(r.url())) attempts.push(r.method())
    })
    for (const [idx, dest] of [
      { target: 'west', thread: 'older-id' },
      { target: 'east', thread: null },
      { target: 'west', thread: 'x'.repeat(129) },
    ].entries()) {
      const key = String(idx).repeat(32)
      await link(p, dest, key)
      await viaNotice(p, key)
      // CHECK notify-panel-no-resume
      await p.waitForFunction(
        (id) => document.querySelector('[aria-label="筛选值"]')?.value === id,
        dest.target,
      )
      assert.equal(await deviceFilter.inputValue(), dest.target)
    }
    assert.deepEqual(attempts, [])
    assert.deepEqual(commandWrites, [])
  }))

test('无效消息类型、票据、过期响应或无效目标均保持当前会话，临时票据不保留在地址栏', () =>
  workbench(async ({ page: p, open, input }) => {
    await open()
    await input.fill('保持不变')
    let count = 0
    let status = 404
    let dest = { target: 'west', thread: 'shared' }
    await p.route('**' + path + '*', (r) => {
      count++
      return r.fulfill({ status, json: dest })
    })
    for (const invalid of [17, undefined, '', ticket.slice(1), ticket + 'x', '!'.repeat(32)])
      await notify(p, invalid ?? null)
    await notify(p, ticket, 'open-thread')
    await p.evaluate(() => {
      location.hash = 'notice=invalid'
    })
    await p.waitForFunction(() => location.hash === '')
    await tick(p)
    // CHECK notify-panel-invalid
    assert.equal(count, 0)
    await viaNotice(p)
    // CHECK notify-panel-expired
    assert.equal(await input.inputValue(), '保持不变')
    status = 200
    for (const value of [null, '', 'x'.repeat(129)]) {
      dest = { ...dest, target: value }
      await viaNotice(p)
      // CHECK notify-panel-invalid-target
      assert(await chat(p, '项目 A').isVisible())
      assert.equal(await input.inputValue(), '保持不变')
    }
    assert.equal(count, 4)
  }))

test('两张通知响应倒序，迟到的旧链接不覆盖新选择', () =>
  workbench(async ({ page: p, open }) => {
    await open()
    const earlier = 'b'.repeat(32)
    const ready = Promise.withResolvers()
    const release = Promise.withResolvers()
    await p.route('**' + path + earlier, async (r) => {
      ready.resolve()
      await release.promise
      await r.fulfill({ json: { target: 'west', thread: 'shared' } })
    })
    await link(p, { target: 'east', thread: 'auxiliary-id' })
    const requested = viaNotice(p, earlier)
    await ready.promise
    await viaNotice(p)
    await chat(p, '辅助项目').waitFor()
    release.resolve()
    await requested
    // CHECK notify-panel-latest
    assert(await chat(p, '辅助项目').isVisible())
  }))

test('工作台失去身份后忽略迟到票据和后续工作线程消息', () =>
  workbench(async ({ page: p, open }) => {
    await open()
    const ready = Promise.withResolvers()
    const release = Promise.withResolvers()
    let reads = 0
    await p.route('**' + path + ticket, async (r) => {
      reads++
      ready.resolve()
      await release.promise
      await r.fulfill({ json: { target: 'west', thread: 'shared' } })
    })
    const flight = viaNotice(p)
    await ready.promise
    await p.evaluate(() => window.dispatchEvent(new Event('rc-login-replaced')))
    const locked = p.getByRole('heading', { name: '登录已变更' })
    await locked.waitFor()
    release.resolve()
    await flight
    await notify(p)
    await tick(p)
    // CHECK notify-panel-replaced
    assert(await locked.isVisible())
    assert.equal(reads, 1)
  }))

test('首屏未登录、退出待核对或邀请链接优先时，不发出通知定位读取', async (t) => {
  for (const mode of ['guest', 'pending', 'invite']) {
    const {
      page: p,
      origin,
      login,
      workspace,
      calls,
    } = await shell(t, mode === 'guest' ? {} : { user: 'viewer' })
    if (mode === 'pending')
      await p.addInitScript(() => {
        sessionStorage.setItem(
          'codex-rc.logout.v1.central',
          JSON.stringify({ mode: 'central', device: 'device-viewer' }),
        )
      })
    await p.goto(
      origin +
        '/?source=demo#notice=' +
        ticket +
        (mode === 'invite' ? '&account=invite&target=east&thread=shared' : ''),
    )
    if (mode === 'guest') await login.waitFor()
    if (mode === 'invite') await workspace.waitFor()
    if (mode === 'pending') await p.getByText('原设备仍已登录，请重试退出。').waitFor()
    if (mode !== 'invite') await notify(p)
    await tick(p)
    // CHECK notify-panel-locked
    assert.equal(new URL(p.url()).hash, '')
    assert(!calls.some((x) => x.includes('notifications/open/')))
  }
})

test('点击无权管理的目标仅复核可见目录，不打开该目标、也不提交消息', () =>
  workbench(async ({ page: p, open, deviceFilter, reads, commandWrites }) => {
    await open()
    const oldCount = reads.length
    await link(p, { target: 'unavailable', thread: 'shared' })
    const refreshed = p.waitForResponse('**/targets/east/threads*')
    await viaNotice(p)
    await refreshed
    await tick(p)
    // CHECK notify-panel-missing-device
    assert(!reads.slice(oldCount).some((path) => path.includes('/unavailable/')))
    assert.equal(await deviceFilter.inputValue(), '')
    assert.deepEqual(commandWrites, [])
  }))
