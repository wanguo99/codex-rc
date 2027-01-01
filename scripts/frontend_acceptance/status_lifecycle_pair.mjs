import assert from 'node:assert/strict'
import { engine } from '../../frontend/tests/fixture-browser.mjs'
import { readdir } from 'node:fs/promises'
import { setTimeout as wait } from 'node:timers/promises'
import { button, mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit } from './status_controls_pair.mjs'
const s = {}
const python = mode === 'python'
// The status row and its reset clock share callbacks with their own listeners.
// Match identities, observe cleanup and continue every native browser call.
function instrument() {
  const clock = new Map(),
    watchers = new Map()
  const audit = (window.statusAudit = { clocks: [], meters: [] })
  const interval = window.setInterval.bind(window)
  const clear = window.clearInterval.bind(window)
  window.setInterval = (callback, ms, ...args) => {
    if (ms !== 30000 || typeof callback !== 'function') return interval(callback, ms, ...args)
    const slot = { calls: 0 }
    const id = interval(
      (...items) => {
        slot.calls++
        return callback.apply(window, items)
      },
      ms,
      ...args,
    )
    slot.id = id
    clock.set(callback, slot)
    return id
  }
  window.clearInterval = (id) => {
    for (const slot of clock.values()) if (slot.id === id) slot.stopped = true
    return clear(id)
  }
  for (const [name, selector] of [
    ['ResizeObserver', '.session-status-bar'],
    ['MutationObserver', '.session-status-bar > .status-row'],
  ]) {
    window[name] = new Proxy(window[name], {
      construct(Type, args) {
        const observer = new Type(...args)
        const observe = observer.observe.bind(observer)
        const disconnect = observer.disconnect.bind(observer)
        let slot
        observer.observe = (node, ...options) => {
          if (!slot && node.matches?.(selector)) {
            slot = { name }
            audit.meters.push(slot)
            if (name === 'ResizeObserver') watchers.set(args[0], slot)
          }
          return observe(node, ...options)
        }
        observer.disconnect = () => {
          if (slot) slot.stopped = true
          return disconnect()
        }
        return observer
      },
    })
  }
  for (const [host, name, map] of [
    [document, 'visibilitychange', clock],
    [window, 'resize', watchers],
  ]) {
    const add = host.addEventListener.bind(host)
    const remove = host.removeEventListener.bind(host)
    host.addEventListener = (type, fn, ...options) => {
      if (type === name && map.has(fn)) {
        const slot = map.get(fn)
        if (map === clock) audit.clocks.push(slot)
        slot[name] = true
      }
      return add(type, fn, ...options)
    }
    host.removeEventListener = (type, fn, ...options) => {
      if (type === name && map.has(fn)) map.get(fn)[name] = false
      return remove(type, fn, ...options)
    }
  }
  // Observe registration on the font set prototype without retaining its wrapper.
  const proto = FontFaceSet.prototype
  const add = proto.addEventListener
  const remove = proto.removeEventListener
  proto.addEventListener = function (type, fn, ...options) {
    if (type === 'loadingdone' && watchers.has(fn)) watchers.get(fn).loadingdone = true
    return add.call(this, type, fn, ...options)
  }
  proto.removeEventListener = function (type, fn, ...options) {
    if (type === 'loadingdone' && watchers.has(fn)) watchers.get(fn).loadingdone = false
    return remove.call(this, type, fn, ...options)
  }
}
async function font() {
  const { strip } = s
  const files = await readdir(new URL('../../frontend/dist/assets/', import.meta.url))
  const name = files.find((file) => /^KaTeX_Main-Regular-[A-Za-z0-9_-]+\.woff2$/.test(file))
  assert.ok(name)
  const result = await strip.evaluate(async (el, url) => {
    const probe = new FontFace('FixtureStatus', 'url("' + url + '")')
    let finished = false,
      native = false,
      measured = 0
    const loaded = (e) => {
      if (e.isTrusted && e.fontfaces && Array.from(e.fontfaces).includes(probe)) native = true
      if (native || !e.isTrusted) finished = true
    }
    const observer = new MutationObserver((records) => {
      if (finished) measured += records.length
    })
    document.fonts.addEventListener('loadingdone', loaded)
    observer.observe(el, { attributes: true, attributeFilter: ['data-measuring'] })
    try {
      document.fonts.add(probe)
      await probe.load()
      await document.fonts.ready
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve())))
      if (!native) {
        document.fonts.dispatchEvent(new Event('loadingdone'))
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve())))
      }
      const meter = window.statusAudit.meters.find((slot) => slot.name === 'ResizeObserver')
      return [
        probe.status,
        finished,
        measured,
        meter?.loadingdone,
        meter?.resize,
        el.isConnected && !el.hasAttribute('data-measuring') && !el.style.height,
        native,
      ]
    } finally {
      observer.disconnect()
      document.fonts.removeEventListener('loadingdone', loaded)
      document.fonts.delete(probe)
    }
  }, '/assets/' + name)
  // The fixture WebKit can load the font without a native completion event.
  // Keep its explicit event assertion separate from native W20 evidence.
  if (!result[6]) assert.equal(engine, 'webkit')
  check(
    result[6] ? 'W20-019' : 'FE8.WebKit.font.simulated',
    result[0] === 'loaded' && result[1] && result[2] >= 2 && result[3] && result[4] && result[5],
    result[6]
      ? '从本构建加载原有字体，真实 loadingdone 后观察测量和恢复，未替换用户字体'
      : '真实字体已加载，未观测原生完成通知，只核对明确派发的 loadingdone 事件响应',
  )
}
async function visibility() {
  const { page, secondary, fold, activate } = s
  if (await fold.isVisible()) await activate(fold)
  const reset = secondary.locator('.reset-window').first()
  await reset.waitFor()
  const first = await reset.textContent()
  assert.ok(first.endsWith('（剩余3m）'))
  await page.evaluate(() => {
    Object.defineProperty(document, 'hidden', { configurable: true, value: true })
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
    document.dispatchEvent(new Event('visibilitychange'))
  })
  await page.waitForFunction(() => window.statusAudit.clocks.some((item) => item.calls === 1), null, {
    timeout: 34000,
  })
  const seconds = s.usage.items[0].windows[0].resetsAt
  check(
    'W20-098',
    (await reset.textContent()) === first &&
      (await page.evaluate(
        (t) => document.hidden && Math.floor((t - Date.now() / 1000) / 60) === 2,
        seconds,
      )),
    '仅模拟文档隐藏标志及事件，真实 30 秒定时器已触发，剩余两分多钟时画面仍保留前台的三分钟',
  )
  const start = performance.now()
  await page.evaluate(() => {
    delete document.hidden
    delete document.visibilityState
    document.dispatchEvent(new Event('visibilitychange'))
  })
  await reset.filter({ hasText: '（剩余2m）' }).waitFor({ timeout: 2500 })
  check(
    'W20-099',
    performance.now() - start < 2500 &&
      (await page.evaluate(
        () =>
          !document.hidden &&
          document.visibilityState === 'visible' &&
          window.statusAudit.clocks.some((item) => item.calls === 1),
      )),
    '恢复浏览器可见性并派发事件后立即按当前时间重算，未等待下一个周期',
  )
}
async function archive() {
  const { page, strip, base, activate, requests } = s
  const type = page.getByLabel('筛选类型', { exact: true })
  const value = page.getByLabel('筛选值', { exact: true })
  if (narrow) await activate(button(page, '返回会话列表'))
  await type.selectOption('status')
  const read = python
    ? page.waitForResponse(
        (r) =>
          r.url().startsWith(base + '/threads?') && new URL(r.url()).searchParams.get('archived') === 'true',
      )
    : null
  await value.selectOption('archived')
  await strip.waitFor({ state: 'detached' })
  if (read) assert.ok((await read).ok())
  const audit = await page.evaluate(() => window.statusAudit)
  const resized = audit.meters.find((slot) => slot.name === 'ResizeObserver')
  check(
    'W20-020',
    resized?.stopped &&
      resized.resize === false &&
      resized.loadingdone === false &&
      audit.meters.some((slot) => slot.name === 'MutationObserver' && slot.stopped),
    '进入归档筛选后原状态栏卸载，尺寸与内容观察器断开，resize 与 loadingdone 监听移除',
  )
  check(
    'W20-100',
    audit.clocks.length > 0 && audit.clocks.every((slot) => slot.stopped && slot.visibilitychange === false),
    '卸载时同一重置回调的 30 秒计时器和可见性监听均释放',
  )
  if (!python) return
  const url = base + '/limits'
  const count = () => requests.filter((item) => item === url).length
  const before = count()
  await wait(32000)
  assert.ok(count() === before && (await value.inputValue()) === 'archived')
  const limits = page.waitForResponse(url)
  await value.selectOption('all')
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  await activate(row)
  const result = await limits
  await s.quota.waitFor()
  check(
    'W20-053',
    result.ok() &&
      (await result.json()).available &&
      count() === before + 1 &&
      (await s.quota.getAttribute('title')) === '额度 75% · 60%',
    '归档页越过刷新间隔没有读取额度，恢复普通视图并选回同一会话后仅一次真实额度 GET',
  )
}
async function run(page, writes, activate) {
  await page.addInitScript(instrument)
  await attach(s, page, writes, async (entry) => {
    if (python && (await entry.getAttribute('data-thread-id'))) await wait(2200)
    await activate(entry)
  })
  await font()
  if (python) await visibility()
  await archive()
  assert.ok(!s.writesOnly().length)
}
await pair(() => fixture(narrow, run, (req) => permit(s, req)))
