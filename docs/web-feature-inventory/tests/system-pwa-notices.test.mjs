import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { runInNewContext } from 'node:vm'
import { assert, root, test } from './harness.mjs'

const code = readFileSync(join(root, 'public/sw.js'), 'utf8')
const origin = 'https://fixture.invalid'
const sample = 'a'.repeat(32)
const copy = (value) => JSON.parse(JSON.stringify(value))
function service(scope = '/') {
  const calls = [],
    handlers = {},
    windows = []
  const state = { allow: true }
  const self = {
    registration: {
      scope: origin + scope,
      showNotification: (title, options) => calls.push(['show', title, copy(options)]),
    },
    clients: {
      matchAll: async (options) => {
        calls.push(['list', copy(options)])
        return windows
      },
      openWindow: async (url) => calls.push(['open', url]),
    },
    addEventListener: (type, callback) => {
      handlers[type] = callback
    },
  }
  const fetch = async (path, opts) => {
    calls.push(['get', path, copy(opts)])
    if (state.failure) throw new Error('offline')
    return { ok: state.allow }
  }
  runInNewContext(code, { URL, self, fetch })
  async function send(type, args) {
    const jobs = []
    handlers[type]({ ...args, waitUntil: (promise) => jobs.push(promise) })
    await Promise.all(jobs)
  }
  const push = (fields) =>
    send('push', {
      data: { json: () => ({ device: 'fixture', ticket: sample, body: '任务已完成', ...fields }) },
    })
  const click = (ticket) =>
    send('notificationclick', {
      notification: {
        close: () => calls.push(['close']),
        data: ticket === undefined ? undefined : { ticket },
      },
    })
  const add = (path, extra = {}) =>
    windows.push({
      url: new URL(path, origin).href,
      focus: async () => calls.push(['focus', path]),
      postMessage: (data) => calls.push(['message', copy(data)]),
      ...extra,
    })
  return { self, state, calls, send, push, click, add }
}

test('四类通知以设备身份和展示专用标志复查，成功后仅显示服务端文案、品牌图标和跳转标记', async () => {
  for (const [index, body] of [
    '有工具或操作等待审批',
    '有问题等待回答',
    '任务已完成',
    '任务执行异常',
  ].entries()) {
    const { calls, push } = service()
    const ticket = String(index).repeat(32)
    await push({ body, ticket })
    // CHECK pwa-notice-display
    assert.deepEqual(calls, [
      [
        'get',
        '/api/v2/notifications/open/' + ticket,
        {
          cache: 'no-store',
          credentials: 'same-origin',
          headers: { 'X-RC-Device': 'fixture', 'X-RC-Notification-Check': 'display' },
          redirect: 'error',
        },
      ],
      ['show', 'Codex RC', { body, icon: '/icons/icon-192.png', tag: ticket, data: { ticket } }],
    ])
  }
})

test('空票据为测试通知，展示前只读本机状态，点击后打开根入口', async () => {
  const { calls, push, click } = service()
  await push({ ticket: '', body: '测试通知已送达' })
  // CHECK pwa-notice-test
  assert.deepEqual(calls, [
    [
      'get',
      '/api/v2/notifications',
      {
        cache: 'no-store',
        credentials: 'same-origin',
        headers: { 'X-RC-Device': 'fixture' },
        redirect: 'error',
      },
    ],
    [
      'show',
      'Codex RC',
      { body: '测试通知已送达', icon: '/icons/icon-192.png', tag: 'test', data: { ticket: '' } },
    ],
  ])
  await click('')
  // CHECK pwa-notice-new-test
  assert.deepEqual(calls.slice(2), [
    ['close'],
    ['list', { type: 'window', includeUncontrolled: true }],
    ['open', origin + '/'],
  ])
})

test('字段类型、票据形状、过期响应和网络异常不会展示通知', async () => {
  const { state, calls, push, send } = service()
  for (const value of [
    { ticket: 17 },
    { ticket: 'x'.repeat(31) },
    { ticket: 'x'.repeat(33) },
    { ticket: '!'.repeat(32) },
    { body: null },
    { device: undefined },
  ]) {
    await push(value)
    // CHECK pwa-notice-shape
    assert.deepEqual(calls, [])
  }
  // CHECK pwa-notice-payload
  await assert.rejects(
    send('push', {
      data: {
        json: () => {
          throw new Error('invalid message')
        },
      },
    }),
    /invalid message/,
  )
  state.allow = false
  await push({})
  await push({ ticket: '' })
  // CHECK pwa-notice-denied
  assert.deepEqual(
    calls.map((c) => c[0]),
    ['get', 'get'],
  )
  state.failure = true
  // CHECK pwa-notice-offline
  await assert.rejects(push({}), /offline/)
  assert.equal(calls.filter((c) => c[0] === 'show').length, 0)
})

test('清除请求只作用于同标题通知，不支持枚举、其他消息、枚举失败均保持静默', async () => {
  const { self, calls, send } = service()
  const clear = () => send('message', { data: 'rc-clear' })
  await clear()
  // CHECK pwa-notice-no-api
  assert.deepEqual(calls, [])
  self.registration.getNotifications = async () => {
    calls.push(['list'])
    return ['Codex RC', 'other', 'Codex RC'].map((title, i) => ({
      title,
      close: () => calls.push(['close', i]),
    }))
  }
  await send('message', { data: 'other' })
  // CHECK pwa-notice-other-message
  assert.deepEqual(calls, [])
  await clear()
  // CHECK pwa-notice-clear
  assert.deepEqual(calls, [['list'], ['close', 0], ['close', 2]])
  self.registration.getNotifications = async () => {
    throw new Error('unsupported')
  }
  await clear()
  // CHECK pwa-notice-clear-fail
  assert.equal(calls.length, 3)
})

test('已打开的同源入口按最近聚焦顺序复用，在登录页及旧页面也只选择第一个可聚焦的顶层窗口', async () => {
  for (const path of ['/', '/login', '/central/', '/central/login']) {
    const { calls, add, click } = service('/central/')
    const current = path + '?entry=1'
    add('https://external.invalid/')
    add('/outside')
    add('/central/', { frameType: 'nested' })
    add('/', {
      focus: async () => {
        calls.push(['closed'])
        throw new Error('closed')
      },
    })
    add(current)
    add('/login?older')
    await click(sample)
    // CHECK pwa-notice-existing
    assert.deepEqual(calls, [
      ['close'],
      ['list', { type: 'window', includeUncontrolled: true }],
      ['closed'],
      ['focus', current],
      ['message', { type: 'rc-open-notice', ticket: sample }],
    ])
  }
})

test('无有效票据时仅聚焦已有窗口，无匹配时按票据有效性打开根路径', async () => {
  for (const ticket of [undefined, '', 'bad', sample]) {
    const fresh = service('/central/')
    fresh.add('/other')
    await fresh.click(ticket)
    // CHECK pwa-notice-window
    assert.deepEqual(fresh.calls.at(-1), [
      'open',
      origin + '/' + (ticket === sample ? '#notice=' + sample : ''),
    ])
    if (ticket === sample) continue
    const running = service()
    running.add('/login')
    await running.click(ticket)
    // CHECK pwa-notice-focus-only
    assert.deepEqual(running.calls, [
      ['close'],
      ['list', { type: 'window', includeUncontrolled: true }],
      ['focus', '/login'],
    ])
  }
})
