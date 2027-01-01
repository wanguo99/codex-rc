// Capture the actual limits object at the production configureLimits loop.
// Keep the values and iteration order intact. Observe only six numeric fields
// and restore the local hooks before the application reads the account.
import { api, auth, mode, origin, button, fixture, pair, check } from './registry_fixture.mjs'

const keys = [
  'messageChars',
  'imageCount',
  'imageSourceBytes',
  'fileCount',
  'textFileBytes',
  'projectFileBytes',
]
function observeLimits({ deployment, identity, keys }) {
  if (self !== top) return
  const original = window.fetch
  let consumer
  const seen = new Set()
  const state = (window.appliedLimits = { deployments: 0 })
  window.fetch = async function (path, options) {
    const url = new URL(path, location.href).href
    if (url === identity) {
      window.fetch = original
      state.beforeAuth = !!consumer && !document.querySelector('.workspace')
      state.consumed = keys.every((k) => seen.has(k))
      state.applied = keys.map((key) => consumer?.[key])
    }
    const reply = await original.call(window, path, options)
    if (url !== deployment) return reply
    state.deployments++
    const parse = reply.json.bind(reply)
    reply.json = async () => {
      const marker = await parse()
      const originalKeys = Object.keys
      Object.keys = function (obj) {
        const names = originalKeys(obj)
        if (names.length === keys.length && keys.every((key) => names.includes(key))) {
          Object.keys = originalKeys
          consumer = obj
          state.initial = keys.map((key) => obj[key])
        }
        return names
      }
      marker.messageLimits = new Proxy(marker.messageLimits, {
        get(target, key, receiver) {
          if (consumer) seen.add(key)
          return Reflect.get(target, key, receiver)
        },
      })
      return marker
    }
    return reply
  }
}

async function limits(page, writes) {
  const deployment = api + 'deployment'
  const identity = auth + 'session'
  const expected =
    mode === 'python' ? [512, 2, 65536, 3, 32768, 131072] : [64000, 10, 20000000, 10, 1048576, 1073741824]
  await page.addInitScript(observeLimits, { deployment, identity, keys })
  const [reply, who] = await Promise.all([
    page.waitForResponse(deployment),
    page.waitForResponse(identity),
    page.goto(origin),
  ])
  await button(page, '登录').waitFor()
  const marker = await reply.json()
  const observed = await page.evaluate(() => window.appliedLimits)
  check(
    'W01-019',
    reply.ok() &&
      who.ok() &&
      !(await who.json()).authenticated &&
      observed.beforeAuth &&
      observed.consumed &&
      observed.deployments === 1 &&
      keys.every(
        (key, i) =>
          marker.messageLimits[key] === expected[i] &&
          observed.applied[i] === expected[i] &&
          (mode === 'python' ? observed.initial[i] > expected[i] : observed.initial[i] === expected[i]),
      ) &&
      writes.length === 0,
    (mode === 'python'
      ? '真实服务配置较小的六项消息限额，浏览器逐一采用低于原值的限额'
      : 'Rust 真实部署提供六项固定最大值，浏览器逐项读取并保持一致') +
      '，均在匿名身份读取前完成。未发送消息或上传文件',
  )
}

async function parser(page, writes) {
  await page.goto(origin)
  await button(page, '登录').waitFor()
  const script = origin + '/assets/boot.js'
  const result = await page.evaluate(async (url) => {
    const key = 'codex-rc.startup-retry'
    const prior = sessionStorage.getItem(key)
    const frame = document.createElement('iframe')
    document.body.append(frame)
    try {
      const view = frame.contentWindow
      const doc = view.document
      doc.open()
      doc.write('<!doctype html><html><head></head><body>')
      const loader = doc.createElement('script')
      loader.src = url
      const loaded = new Promise((resolve, reject) => {
        loader.onload = resolve
        loader.onerror = reject
      })
      doc.head.append(loader)
      await loaded
      sessionStorage.setItem(key, '1')
      const entry = doc.createElement('script')
      entry.type = 'module'
      doc.head.append(entry)
      const loading = doc.readyState === 'loading'
      entry.dispatchEvent(new view.Event('error'))
      doc.write('<main data-codex-startup><p role="status">fixture</p></main>')
      const before = doc.querySelector('[role=status]').textContent
      const ready = new Promise((resolve) =>
        doc.addEventListener('DOMContentLoaded', resolve, { once: true }),
      )
      doc.close()
      await ready
      const after = doc.querySelector('[role=status]').textContent
      return loading && before === 'fixture' && after === '工作台入口加载失败，请重新加载。'
    } finally {
      frame.remove()
      if (prior === null) sessionStorage.removeItem(key)
      else sessionStorage.setItem(key, prior)
    }
  }, script)
  check(
    'W01-009',
    result && (await button(page, '登录').isVisible()) && !writes.length,
    '实际 boot.js 在同源合成解析文档中收到模块错误，首屏在错误后插入，真实 DOMContentLoaded 到来才更新提示，父登录页保持可用。生产脚本默认 defer，本分支为受控触发',
  )
}
await pair(async () => {
  await fixture(false, limits)
  await fixture(false, parser)
})
