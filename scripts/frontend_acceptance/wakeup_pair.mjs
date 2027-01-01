// Real WSS and HTTP against a single disposable, synthetic native reader.
// Inject faults only into this browser. Do not emit a native command or send the draft.
import assert from 'node:assert/strict'
import { setTimeout as delay } from 'node:timers/promises'
import { api, check, fixture, login, origin, pair, password } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

function observe() {
  const state = (window.wake = { sockets: [], clears: 0, attempts: 0, failed: 0 })
  Object.defineProperty(navigator, 'serviceWorker', {
    configurable: true,
    value: {
      register: async () => {},
      controller: {
        postMessage(value) {
          if (value === 'rc-clear') state.clears++
        },
      },
    },
  })
  window.WebSocket = new Proxy(window.WebSocket, {
    construct(target, args) {
      if (args[0] !== 'wss://' + location.host + '/api/v2/events') throw new Error('unexpected socket')
      const socket = new target(...args)
      state.sockets.push(socket)
      const send = socket.send.bind(socket)
      socket.send = (text) => {
        if (JSON.parse(text).type === 'workbench.ping') {
          state.attempts++
          if (state.reject) {
            state.reject = false
            state.failed++
            throw new Error('controlled send failure')
          }
        }
        send(text)
      }
      // Never forge a successful response. Retain only this one frame until released.
      socket.addEventListener('message', (event) => {
        if (state.hold && JSON.parse(event.data).type === 'workbench.pong') {
          event.stopImmediatePropagation()
          state.release = () => socket.onmessage(event)
        }
      })
      return socket
    },
  })
  state.visibility = (hidden) => {
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      value: hidden ? 'hidden' : 'visible',
    })
    Object.defineProperty(document, 'hidden', { configurable: true, value: hidden })
    document.dispatchEvent(new Event('visibilitychange'))
  }
  state.pageshow = (persisted) => window.dispatchEvent(Object.assign(new Event('pageshow'), { persisted }))
  state.online = () => window.dispatchEvent(new Event('online'))
  state.closeWith = (code) => state.sockets.at(-1).onclose(new CloseEvent('close', { code }))
}
const clearCount = (page) => page.evaluate(() => window.wake.clears)
async function until(ready, ms = 10000) {
  const deadline = performance.now() + ms
  while (!ready()) {
    assert.ok(performance.now() < deadline)
    await delay(25)
  }
}
async function exercise(touch, page, writes, activate, select) {
  await page.addInitScript(observe)
  const streams = [],
    reads = []
  page.on('response', (reply) => {
    if (reply.ok() && reply.request().method() === 'GET') reads.push(new URL(reply.url()).pathname)
  })
  page.on('websocket', (socket) => {
    const current = { created: performance.now(), visibility: [], pings: [], pongs: [], selections: [] }
    streams.push(current)
    socket.on('close', () => {
      current.closed = true
    })
    socket.on('framesent', ({ payload }) => {
      const frame = JSON.parse(payload)
      if (frame.type === 'workbench.visibility')
        current.visibility.push({ visible: frame.visible, at: performance.now() })
      if (frame.type === 'workbench.ping') current.pings.push(frame.sequence)
      if (frame.type === 'transcript.subscribe' && frame.scope) current.selections.push(frame)
    })
    socket.on('framereceived', ({ payload }) => {
      const value = JSON.parse(payload)
      if (value.schemaVersion !== 2) return
      if (value.type === 'workbench.pong') current.pongs.push(value.sequence)
      if (value.type === 'targets.changed') current.targets = value.targets
      if (value.type === 'transcript.live' && value.reset) current.reset = value.subscription
    })
  })
  const info = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const target = (await (await info).json()).items[0]
  const entry = page
    .locator('.thread-entry')
    .filter({ has: page.getByText('alpha current', { exact: true }) })
  await entry.waitFor()
  const id = await entry.getAttribute('data-thread-id')
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const path = select(base, id)
  const control = new URL(path + '/control').pathname
  const pending = new URL(base + '/pending').pathname
  const initial = streams[0]
  await until(() => initial?.visibility.length && initial?.targets?.[target.id])
  const epoch = initial.targets[target.id].epoch
  const valid = (s) =>
    s?.targets?.[target.id]?.epoch === epoch &&
    s.selections.some(
      ({ scope, subscription }) =>
        scope.target === target.id &&
        scope.epoch === epoch &&
        scope.threadId === id &&
        subscription === s.reset,
    )
  const counts = (s) => s.visibility.map((item) => item.visible).join()
  check('W22-021', initial.visibility[0].visible === true, '真实事件通道初次打开先报告当前可见')
  check('W22-027', (await clearCount(page)) === 1, '首次进入可见页面向模拟 Worker 控制器投递一次 rc-clear')
  await activate(entry.locator('.thread-row'))
  await page.locator('.chat .transcript').getByText('alpha paired message', { exact: true }).waitFor()
  await until(() => valid(initial))
  const input = page.getByLabel('会话消息输入', { exact: true }),
    send = page.locator('.composer button.send')
  const writable = () => page.locator('.composer button.send:enabled').waitFor()
  const draft = 'unsubmitted fixture draft'
  await input.fill(draft)
  await writable()
  check(
    touch ? 'W22-118' : 'W22-117',
    initial.selections.length === 1 && valid(initial),
    '真实版本表后单选目标、实际代次和会话，收到同一订阅号的重置帧',
  )
  if (!touch) {
    await until(() => initial.visibility.length >= 2, 25000)
    check(
      'W22-022',
      counts(initial) === 'true,true' && initial.visibility[1].at - initial.visibility[0].at >= 19000,
      '真实等待前台 20 秒续报，期间没有额外连接',
    )
  }
  const count = initial.visibility.length
  await page.evaluate(() => window.dispatchEvent(new Event('pagehide')))
  await until(() => initial.visibility.length === count + 1)
  check('W22-023', !initial.visibility.at(-1).visible, '合成 pagehide 后真实通道报告不可见')
  await page.evaluate(() => window.wake.pageshow(false))
  await delay(100)
  assert.equal(initial.visibility.length, count + 1)
  assert.equal(initial.pings.length, 0)
  await page.evaluate(() => window.wake.pageshow(true))
  await until(() => initial.pongs.length === 1)
  check(
    'W22-026',
    initial.visibility.at(-1).visible && initial.pings[0] === 1 && initial.pongs[0] === 1,
    '合成 pageshow 仅在 persisted 为真时重新报告并收到服务端同序 pong',
  )
  check('W22-029', (await clearCount(page)) === 2, '从页面缓存恢复时再清除一次模拟通知')
  await page.evaluate(() => window.wake.visibility(true))
  await until(() => initial.visibility.length === count + 3)
  check(
    'W22-024',
    !initial.visibility.at(-1).visible && (await clearCount(page)) === 2,
    '合成切到后台后报告隐藏，不清除通知',
  )
  await page.evaluate(() => window.wake.visibility(false))
  await until(() => initial.pongs.length === 2)
  check(
    'W22-025',
    initial.visibility.at(-1).visible && initial.pings[1] === 2 && initial.pongs[1] === 2,
    '前台恢复报告可见并再次完成同序探测',
  )
  check('W22-028', (await clearCount(page)) === 3, '前台恢复请求模拟 Worker 清理通知')
  await writable()
  const before = reads.length
  await page.evaluate(() => {
    window.wake.hold = true
    window.wake.online()
    window.wake.online()
  })
  await page.waitForFunction(() => !!window.wake.release)
  await page.getByText('正在同步会话状态…', { exact: true }).waitFor()
  check(
    'W22-030',
    initial.pings.length === 3 && streams.length === 1,
    '短时两次 online 复用同一探测，保持原通道',
  )
  check(
    'W22-031',
    initial.pings.join() === '1,2,3' && initial.selections.length === 1,
    '探测序号递增，无额外正文订阅',
  )
  check(
    'W22-104',
    (await send.isDisabled()) &&
      !(await page.locator('.reader-lifecycle button').count()) &&
      (await input.inputValue()) === draft,
    '扣住真实 pong 期间禁用发送与接入，保留未发送草稿',
  )
  await page.evaluate(() => {
    const socket = window.wake.sockets.at(-1)
    for (const [schemaVersion, sequence] of [
      [1, 3],
      [2, 2],
    ]) {
      socket.onmessage(
        new MessageEvent('message', {
          data: JSON.stringify({ type: 'workbench.pong', schemaVersion, sequence }),
        }),
      )
    }
  })
  assert.ok(await send.isDisabled())
  await page.evaluate(() => {
    window.wake.hold = false
    window.wake.release()
    delete window.wake.release
  })
  await until(() => reads.slice(before).includes(control) && reads.slice(before).includes(pending))
  await writable()
  check(
    'W22-032',
    initial.pongs.join() === '1,2,3' && streams.length === 1,
    '错误版本和旧序号均未解除探测，真实同序应答后才恢复',
  )
  check(
    'W22-105',
    (await input.inputValue()) === draft && (await send.isEnabled()),
    '前台复核后恢复操作资格，草稿仍在，未触发发送',
  )
  check('W22-106', reads.slice(before).includes(control), '重读当前目标与会话控制')
  check('W22-107', reads.slice(before).includes(pending), '同一在线目标待办索引重读')
  const notice = page.locator('.service-notice:visible')
  const active = () => streams.at(-1)
  async function reconnect(kind) {
    const index = streams.length,
      old = active(),
      since = reads.length
    const start = performance.now()
    await page.evaluate((kind) => {
      const wake = window.wake,
        socket = wake.sockets.at(-1)
      switch (kind) {
        case 'network':
          socket.close()
          break
        case 'timeout':
          wake.hold = true
          wake.online()
          break
        case 'throw':
          wake.reject = true
          wake.online()
          break
        case 'closing':
          socket.close()
          wake.online()
          break
        case 'update':
          socket.onmessage(
            new MessageEvent('message', {
              data: JSON.stringify({ type: 'service.updating', schemaVersion: 2 }),
            }),
          )
          break
        case 'restart':
          wake.closeWith(1012)
          break
        default:
          wake.online()
          wake.closeWith(kind)
          break
      }
    }, kind)
    const planned = kind === 'update' || kind === 'restart'
    if (kind === 'network') {
      await page.getByText('正在恢复连接…', { exact: true }).waitFor()
      check(
        'W22-131',
        performance.now() - start >= 620 && (await notice.getAttribute('data-state')) === 'network',
        '主动关闭浏览器侧 WSS 后约 700 毫秒才显示普通恢复提示',
      )
      check(
        'W22-134',
        await notice.evaluate(
          (el) =>
            el.getAttribute('role') === 'status' &&
            el.getAttribute('aria-live') === 'polite' &&
            el.getAttribute('aria-atomic') === 'true' &&
            getComputedStyle(el).pointerEvents === 'none' &&
            !el.contains(document.activeElement),
        ),
        '提示有状态播报，指针穿透且未夺取焦点',
      )
      check(
        'W22-221',
        await notice.evaluate((el) => {
          const style = getComputedStyle(el, '::before')
          return style.animationDuration === '1s' && style.animationIterationCount === 'infinite'
        }),
        '默认动态效果下一秒一圈的连接指示',
      )
    }
    if (planned) {
      const update = kind === 'update'
      await page.locator('.service-notice[data-state="' + kind + '"]:visible').waitFor()
      check(
        update ? 'W22-129' : 'W22-130',
        (await notice.innerText())
          .replace(/\s/g, '')
          .includes(update ? '服务更新中，正在自动重连' : '服务重启中，正在自动重连') &&
          streams.length === index,
        '合成浏览器侧' + (update ? '服务更新帧' : '1012 关闭') + '，新通道前显示计划内提示，真实服务未重启',
      )
    }
    if (kind === 'timeout') {
      await page.waitForFunction(() => !!window.wake.release)
      await page.evaluate(() => {
        window.wake.hold = false
      })
    }
    await until(() => streams.length === index + 1 && old.closed && valid(active()))
    await writable()
    const elapsed = active().created - start
    const delayed = planned || ['network', 'timeout', 1008, 1013].includes(kind)
    assert.ok(delayed ? elapsed >= 1850 : elapsed < 1900)
    assert.equal(active().selections.length, 1)
    assert.equal(await input.inputValue(), draft)
    assert.equal(await send.isEnabled(), true)
    assert.equal(
      await page.locator('.chat .transcript').getByText('alpha paired message', { exact: true }).count(),
      1,
    )
    await until(() => reads.slice(since).includes('/api/v2/appearance'))
    if (kind === 'network') {
      check(
        'W22-015',
        delayed && initial.closed && valid(active()),
        '浏览器关闭真实 WSS，约两秒自动重连并重新订阅同一会话一次',
      )
      check(
        'W24-141',
        reads.slice(since).includes('/api/v2/appearance'),
        '重连后重核个人设置，本夹具没有提醒变更',
      )
      const now = active().visibility.length
      await page.evaluate(() => window.wake.sockets[0].onopen(new Event('open')))
      await delay(80)
      check('W22-017', now === active().visibility.length, '测试旧 WSS 的迟到打开回调，不在新通道续报')
      await page.evaluate(() =>
        window.wake.sockets[0].onmessage(
          new MessageEvent('message', {
            data: JSON.stringify({ type: 'service.updating', schemaVersion: 2 }),
          }),
        ),
      )
      await delay(80)
      check(
        'W22-018',
        streams.length === index + 1 && !(await notice.count()) && valid(active()),
        '旧通道的合成迟到更新帧不会覆盖新连接状态',
      )
      await page.evaluate(() => window.wake.sockets[0].onclose(new CloseEvent('close', { code: 1012 })))
      await delay(2100)
      check(
        'W22-019',
        streams.length === index + 1 && !(await notice.count()) && valid(active()),
        '旧引用迟到关闭后超过正常重试间隔没有再拨号',
      )
    } else if (planned) {
      check(
        kind === 'update' ? 'W22-014' : 'W22-016',
        elapsed >= 1850 && valid(active()),
        '计划内故障后重新协商版本表，同一目标与会话收到重置帧',
      )
      const restored = page.locator('.service-notice[data-state=restored]:visible')
      await restored.waitFor()
      check(
        'W22-133',
        (await restored.innerText()).replace(/\s/g, '').includes('服务已恢复，已自动重连'),
        '新通道恢复真实版本表后显示自动重连成功',
      )
      const since = performance.now()
      const staticCheck = await restored.evaluate((el) => {
        const style = getComputedStyle(el, '::before')
        return (
          style.animationName === 'none' && style.borderRadius === '0px' && style.borderRightWidth === '2px'
        )
      })
      await restored.waitFor({ state: 'hidden' })
      check(
        'W22-223',
        staticCheck && performance.now() - since >= 1500,
        '恢复状态下旋转标识变为静态对勾，随后自动消失',
      )
    } else {
      const fault = {
        timeout: ['W22-033', '扣住真实 pong 超时'],
        throw: ['W22-034', '模拟单次探测发送异常'],
        closing: ['W22-035', '唤醒时原连接正在关闭'],
        1006: ['W22-036', '探测中合成普通断开'],
        1008: ['W22-037', '探测中合成访问拒绝'],
        1013: ['W22-038', '探测中合成容量限制'],
      }[kind]
      if (kind === 'throw') assert.equal(await page.evaluate(() => window.wake.failed), 1)
      check(
        fault[0],
        valid(active()) && old.closed,
        fault[1] + (delayed ? '，约两秒后' : '，立即') + '替换真实 WSS，保留原会话与未发草稿',
      )
    }
  }
  await reconnect('network')
  await reconnect(touch ? 'restart' : 'update')
  for (const kind of touch ? ['throw', 1006, 1013] : ['timeout', 'closing', 1008]) await reconnect(kind)
  check(
    'FE1.wakeup.scope',
    streams.length === 6 &&
      writes.every(
        (url) =>
          url === api + 'auth/login' || url === base + '/preferences' || url.startsWith(path + '/reading?'),
      ),
    '仅测试登录、已读和阅读位置，未发送草稿或创建会话',
  )
}

await pair(async () => {
  for (const touch of [false, true]) {
    const { select, permit } = readerAccess()
    await fixture(touch, (page, writes, activate) => exercise(touch, page, writes, activate, select), permit)
  }
})
