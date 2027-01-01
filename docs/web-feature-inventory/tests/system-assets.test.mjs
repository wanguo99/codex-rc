import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { compileFunction } from 'node:vm'
import { assert, component, test, load, root } from './harness.mjs'

async function assetLab(t) {
  const p = await component(t)
  await p.evaluate(async () => {
    const { useAssetRefresh } = await import('/src/workspace/assetRefresh.ts')
    window.timers = new Map()
    const timeout = window.setTimeout,
      clear = window.clearTimeout
    let id = -1
    window.setTimeout = (func, delay, ...args) => {
      if (![2000, 2500, 8000].includes(delay)) return timeout(func, delay, ...args)
      timers.set(--id, { func, delay })
      return id
    }
    window.clearTimeout = (key) => (timers.has(key) ? timers.delete(key) : clear(key))
    window.runTimer = (delay) => {
      const pair = Array.from(timers).find(([, v]) => delay === v.delay)
      if (!pair) throw Error('no refresh timer ' + delay)
      timers.delete(pair[0])
      pair[1].func()
    }
    window.delays = () => Array.from(timers.values()).map((v) => v.delay)
    const entry = document.querySelector('script[type="module"][src]')
    window.fixture = (path = '/assets/index-previous.js') => {
      window.assetApp?.unmount()
      entry.setAttribute('src', path)
      window.assetApp = Vue.createApp({
        setup() {
          window.check = useAssetRefresh(() => !!window.busy)
          return () => null
        },
      })
      assetApp.mount('#app')
    }
    window.records = []
    window.html =
      '<html data-codex-startup><script type="module" src="/assets/index-next.js"></script></html>'
    window.respond = (body = html, status = 200, type = 'text/html') =>
      new Response(body, { status, headers: { 'content-type': type } })
    const original = window.fetch
    window.fallback = () => respond()
    window.fetch = async (path, init) => {
      if (path !== location.pathname) return original(path, init)
      records.push([path, init.cache, init.credentials, init.referrerPolicy, init.redirect, init.signal])
      return fallback(init)
    }
  })
  return p
}

test('恢复后只认可有效 HTML 外壳的新入口，探测不带凭据或来源', async (t) => {
  const p = await assetLab(t)
  const r = await p.evaluate(async () => {
    fixture('/src/main.ts')
    await check()
    const dev = records.length
    fixture()
    const pending = []
    for (const response of [
      () => respond(html, 503),
      () => respond(html, 200, 'text/plain'),
      () => respond(html.replace('data-codex-startup', '')),
      () => respond(html.replace('next', 'previous')),
      () => respond(html.replace('/assets/', '/other/')),
      () => {
        throw Error('unavailable')
      },
      () => respond(),
    ]) {
      window.fallback = response
      await check()
      pending.push(delays().includes(2500))
    }
    return [dev, pending, records[0].slice(0, 5), delays()]
  })
  // CHECK sys-assets-request
  assert.deepEqual(r[2], ['/__screen', 'no-store', 'omit', 'no-referrer', 'error'])
  // CHECK sys-assets-validate
  assert.deepEqual([r[0], r[1], r[3]], [0, [false, false, false, false, false, false, true], [2500]])
})

test('重入取消前次探测，八秒期限中止未完成请求，卸载清理', async (t) => {
  const p = await assetLab(t)
  const r = await p.evaluate(async () => {
    fixture()
    window.fallback = ({ signal }) =>
      new Promise((resolve, reject) => signal.addEventListener('abort', () => reject(signal.reason)))
    const first = check()
    const second = check()
    await first
    const snapshot = () => records.map((v) => v.at(-1).aborted)
    const pre = snapshot()
    runTimer(8000)
    await second
    const post = snapshot()
    window.fallback = () => respond()
    await check()
    const delay = delays()
    assetApp.unmount()
    return [pre, post, delay, delays(), snapshot()]
  })
  // CHECK sys-assets-cancel
  assert.deepEqual(r, [[true, false], [true, true], [2500], [], [true, true, true]])
})

test('后台、工作台忙、原生或语义弹层、输入焦点逐次延后，空闲后实际重新加载', async (t) => {
  const p = await assetLab(t)
  const r = await p.evaluate(async () => {
    fixture()
    let hidden = true
    Object.defineProperty(document, 'hidden', { get: () => hidden })
    await check()
    const list = []
    const defer = (delay) => {
      runTimer(delay)
      list.push(delays())
    }
    defer(2500)
    hidden = false
    window.busy = true
    defer(2000)
    window.busy = false
    for (const tag of ['dialog', 'section', 'input', 'textarea', 'article']) {
      const node = document.createElement(tag)
      document.body.append(node)
      if (tag === 'dialog') node.show()
      else if (tag === 'section') node.setAttribute('role', 'dialog')
      else {
        if (tag === 'article') node.contentEditable = 'true'
        node.focus()
      }
      defer(2000)
      node.remove()
    }
    return list
  })
  // CHECK sys-assets-busy
  assert.deepEqual(
    r,
    Array.from({ length: 7 }, () => [2000]),
  )
  const navigation = p.waitForEvent('framenavigated', { predicate: (frame) => frame === p.mainFrame() })
  await p.evaluate(() => runTimer(2000))
  await navigation
  // CHECK sys-assets-reload
  assert.equal(await p.evaluate(() => performance.getEntriesByType('navigation')[0].type), 'reload')
})

// Run the original setup callback against isolated reactive values, one guard at a time.
test('工作台逐项阻止新版空闲重载，已确认投递不阻塞', () => {
  const ts = load('typescript')
  const source = readFileSync(join(root, 'src/workspace/SessionWorkspace.vue'), 'utf8')
  const { descriptor } = load('vue/compiler-sfc').parse(source)
  const file = ts.createSourceFile('setup.ts', descriptor.scriptSetup.content, ts.ScriptTarget.Latest, true)
  const calls = []
  function visit(node) {
    if (ts.isCallExpression(node) && node.expression.getText(file) === 'useAssetRefresh') calls.push(node)
    ts.forEachChild(node, visit)
  }
  visit(file)
  assert.equal(calls.length, 1)
  const probe = calls[0].arguments[0]
  assert.ok(ts.isArrowFunction(probe))
  const guards = [
    'streamIssue',
    'recovering',
    'serviceUpdates',
    'props.shellModal',
    'props.connectionsLocked',
    'activePanel',
    'workspaceModalOpen',
    'batchMode',
    'messageSearchOpen',
    'commandBusy',
    'lifecycleBusy',
    'batchBusy',
    'projectFileProgress',
    'attachmentReading',
    'composerInput',
    'drafts',
    'hasAnswerDraft',
    'outgoing',
  ]
  const scope = (active) =>
    Object.fromEntries(
      guards.map((key) => {
        const value = active === key
        if (key === 'serviceUpdates') return [key, { progressOpen: { value } }]
        if (key.startsWith('props.'))
          return [
            'props',
            {
              shellModal: active === 'props.shellModal',
              connectionsLocked: active === 'props.connectionsLocked',
            },
          ]
        if (key === 'projectFileProgress') return [key, { value: value ? 0 : null }]
        if (key === 'composerInput') return [key, { value: { composing: value } }]
        if (key === 'drafts') return [key, { hasDraft: () => value }]
        if (key === 'hasAnswerDraft') return [key, () => value]
        if (key === 'outgoing') return [key, { value: [{ state: value ? 'submitting' : 'confirmed' }] }]
        return [key, { value }]
      }),
    )
  const callback = compileFunction('return (' + probe.getText(file) + ')()', Object.keys(scope()))
  assert.equal(callback(...Object.values(scope())), false)
  for (const key of guards) {
    // CHECK sys-assets-guard
    assert.equal(callback(...Object.values(scope(key))), true, key)
  }
})
