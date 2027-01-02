import assert from 'node:assert/strict'
import { isDeepStrictEqual } from 'node:util'
import { api, origin, narrow, mode, button, pair, check } from './registry_fixture.mjs'
import {
  client,
  ids,
  one,
  latest,
  open,
  cleared,
  peersAgree,
  until,
  stage,
  submit,
  completeIndex,
} from './interaction_pair.mjs'

const recorded = (a, b, n) =>
  ids.size === n &&
  !a.outgoing.length &&
  b.outgoing.length === n &&
  [a, b].every((p) => p.writes.filter((url) => url.endsWith('/responses')).length === p.outgoing.length)
const row = (p) => one(p.items)
const key = (p) => p.first.key
const deny = (root) => button(root, '拒绝')
const waiting = (root) => root.locator('.interaction-submit-status').filter({ hasText: '已提交，等待确认' })

async function sameDeviceTab(peer) {
  const tab = await peer.page.context().newPage()
  const state = { errors: 0, writes: 0, tab, details: [] }
  tab.on('pageerror', () => state.errors++)
  tab.on('request', (r) => {
    if (r.method() !== 'GET') state.writes++
  })
  tab.on('response', (r) => {
    if (r.ok() && r.url() === peer.path + '/interactions') state.details.push(r)
  })
  await tab.addInitScript(() => {
    window.WebSocket = new Proxy(window.WebSocket, {
      construct(Native, args) {
        if (args[0] !== 'wss://' + location.host + '/api/v2/events') throw Error('unexpected socket')
        return new Native(...args)
      },
    })
  })
  const session = tab.waitForResponse(api + 'auth/session')
  await tab.goto(origin)
  const auth = await (await session).json()
  state.dock = tab.locator('.interaction-dock')
  await deny(state.dock).waitFor()
  const view = await state.details.at(-1).json()
  check(
    'FE7-pending-tab',
    auth.authenticated &&
      auth.deviceId === peer.device &&
      view.targetId === peer.target &&
      view.threadId === peer.thread &&
      view.epoch === peer.epoch &&
      isDeepStrictEqual(one(view.pending), peer.first) &&
      !state.errors &&
      !state.writes,
    '同一设备新增标签页，登录、目标、代次和交互内容一致，无新增写请求',
  )
  return state
}

async function prove(a, b, aux) {
  const { page, thread, path, base, target, epoch } = b
  const urls = {
    details: path + '/interactions',
    operations: base + '/operations?' + new URLSearchParams({ threadId: thread }),
    targets: api + 'targets',
    control: path + '/control',
    answer: path + '/interactions/' + encodeURIComponent(key(b)) + '/responses',
  }
  const traffic = []
  const track = (req) => {
    for (const [read, url] of Object.entries(urls)) if (req.url() === url) traffic.push({ read, req })
  }
  const count = (kind) => traffic.filter((item) => item.read === kind).length
  const first = (kind) => traffic.find((item) => item.read === kind).req
  const inspect = async (req) => {
    const response = await req.response()
    assert.ok(response?.ok() && req.method() === 'GET')
    return response.json()
  }
  // Delay consumption of the application's own H091 response. Never mock,
  // replace or resend it. All traffic still goes through the shared route guard.
  await page.evaluate((url) => {
    const original = window.fetch
    let release
    const wait = new Promise((resolve) => {
      release = resolve
    })
    const state = {
      count: 0,
      release: () => {
        window.fetch = original
        release()
      },
    }
    window.pendingBarrier = state
    window.fetch = async (...args) => {
      const [path, options] = args
      const result = await original(...args)
      if (
        typeof path === 'string' &&
        new URL(path, location.origin).href === url &&
        (options?.method ?? 'GET') === 'GET'
      ) {
        state.count++
        await wait
      }
      return result
    }
  }, urls.details)
  const negative = deny(b.dock)
  await until(() => negative.isEnabled())
  page.on('request', track)
  const sent = await submit(b, b.first, { choice: 'decline' }, async () => {
    try {
      // Deliberate same-frame reentry on a fake pending approval. The page guard
      // accepts exactly one response and the synthetic endpoint never executes it.
      const clicks = await negative.evaluate((el) => {
        let n = 0
        el.addEventListener('click', () => n++)
        el.click()
        el.click()
        return n
      })
      await until(
        () => count('targets') && count('operations') && page.evaluate(() => window.pendingBarrier.count > 0),
      )
      await b.dock.waitFor({ state: 'detached' })
      const quiet = () => !count('answer') && !count('control') && recorded(a, b, 0)
      const [ops, envs] = await Promise.all(['operations', 'targets'].map((name) => inspect(first(name))))
      await stage('inspection')
      check(
        'W18-748',
        quiet() &&
          Array.isArray(ops.items) &&
          ops.items.every((item) => item.targetId === target && item.threadId === thread),
        '暂扣 H091 返回数据时，H067 已按原目标和会话请求并返回近期操作',
      )
      check(
        'W18-749',
        quiet() && envs.items.some((e) => e.id === target && e.manageable && e.connectionState === 'online'),
        '暂扣 H091 返回数据时，H045 已确认当前在线且可管理的目标',
      )
      check(
        'W18-626',
        quiet() && !(await b.dock.count()) && (await a.dock.isVisible()) && (await aux.dock.isVisible()),
        '派发前核对期间立即隐藏本页交互，另一设备和同设备其他标签页仍可见，尚未写入',
      )
      check(
        'W18-620',
        clicks === 2 && quiet() && count('details') === 1 && count('operations') === 1,
        '同一帧两次合成拒绝点击，只开始一次 H091 与 H067 核对',
      )
    } finally {
      await page.evaluate(() => window.pendingBarrier.release())
    }
  })
  page.off('request', track)
  const details = await inspect(first('details'))
  const control = await inspect(first('control'))
  const exact = sent && count('answer') === 1 && recorded(a, b, 1)
  const original = one(details.pending)
  check(
    'W18-746',
    exact &&
      details.attached &&
      !details.pendingUncertain &&
      details.threadId === thread &&
      details.targetId === target &&
      details.epoch === epoch &&
      isDeepStrictEqual(original, b.first),
    'H091 与同设备展示内容、请求键、版本、目标及代次完全一致，允许一次合成拒绝',
  )
  const order = traffic.map((t) => t.read)
  check(
    'W18-747',
    exact &&
      order.indexOf('control') > order.indexOf('details') &&
      order.indexOf('control') < order.indexOf('answer') &&
      control.targetId === target &&
      control.epoch === epoch &&
      control.thread.id === thread &&
      one(control.thread.pendingKeys) === key(b),
    '页面读取 H091 后才出现同一会话 H086，复核本次待办键后才出现 H092',
  )
  const post = first('answer')
  const record = await (await post.response()).json()
  const bound =
    record.operationId === b.outgoing[0].operationId &&
    record.action === 'interaction' &&
    record.targetId === target &&
    record.threadId === thread
  check(
    'W18-753',
    exact && bound && post.postDataJSON().contextVersion === original.contextVersion,
    '实际操作号、上下文版本、会话和目标都与单次 H092 对应',
  )
  check(
    'W18-754',
    exact && bound && b.outgoing[0].data.choice === 'decline',
    '同键双击只产生一份明确拒绝和一个操作号',
  )
  await stage('waiting')
  return record
}

async function verify(a, b) {
  check(
    'FE7-pending-devices',
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.target === b.target &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      peersAgree(a.first, b.first),
    '两个独立设备、同一目标和合成会话，控制上游完成通知的时机',
  )
  await Promise.all([open(a), open(b)])
  const aux = await sameDeviceTab(b)
  await b.page.bringToFront()
  const record = await prove(a, b, aux)
  check(
    'FE7-pending-receipt',
    record.state === 'awaiting_confirmation' && recorded(a, b, 1),
    '上游尚未通知完成，H092 只返回等待确认',
  )
  const python = mode === 'python'
  const indexes = await Promise.all(
    [a, b].map((p) =>
      completeIndex(p, (index) => {
        const item = row(index)
        return (
          item?.threadId === p.thread &&
          item.pendingCount === 1 &&
          item.attached &&
          !item.pendingUncertain &&
          item.blockingAttention &&
          (python ? item.pendingKeys.length === 0 : one(item.pendingKeys) === key(p))
        )
      }),
    ),
  )
  await b.dock.waitFor({ state: 'detached' })
  check(
    python ? 'FE7-pending-index-python' : 'FE7-pending-index-rust',
    indexes.length === 2 && recorded(a, b, 1),
    python
      ? 'Python 确认前保留待办计数和阻塞状态，移除已交付的可响应键'
      : 'Rust 确认前保留待办计数、阻塞状态和原键，详情须锁定',
  )
  if (python) await a.activate(button(a.page, '查看待处理交互'))
  const left = await latest(a, (r) => r.key === key(a) && r.submitted)
  await waiting(a.dock).waitFor()
  // The third tab may retire this key when its pending index no longer includes it.
  await until(
    async () =>
      (python && !(await aux.dock.count())) ||
      ((await waiting(aux.dock).isVisible()) && (await deny(aux.dock).isDisabled())),
  )
  check(
    'W18-625',
    left.pending[0].submitted && (await deny(a.dock).isDisabled()) && recorded(a, b, 1),
    (python ? '另一端手工打开' : '另一端自动更新') +
      '后显示已提交等待确认，禁用再次拒绝。同设备其他标签页没有可用拒绝',
  )
  check(
    'W18-629',
    !(await b.dock.count()) &&
      (await b.dot.count()) === 1 &&
      (await a.dot.count()) === 1 &&
      recorded(a, b, 1),
    '完整索引仍有待办计数，已提交页面不重复弹出或重放，两端保留待办提示',
  )
  await stage('release')
  await cleared(a, b)
  await aux.dock.waitFor({ state: 'detached' })
  await Promise.all([a, b].map((p) => completeIndex(p, (snapshot) => snapshot.items.length === 0)))
  await stage('final')
  check(
    'FE7-pending-final',
    !aux.errors && !aux.writes && recorded(a, b, 1),
    '合成目标明确完成后两端完整索引均退场，第三标签页同步消失，无额外写入或页面错误',
  )
  await Promise.all([a.page, b.page, aux.tab].map((page) => page.waitForLoadState('networkidle')))
}
await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b))))
