import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

test('notifications: verify device before display and open only this installation', async () => {
  const handlers = {},
    shown = [],
    opened = []
  let allowed = false
  const checks = []
  const scope = 'https://fixture.invalid/'
  const self = {
    registration: { scope, showNotification: (title, options) => shown.push({ title, ...options }) },
    clients: { matchAll: async () => [], openWindow: (url) => opened.push(url) },
    addEventListener: (name, listener) => {
      handlers[name] = listener
    },
  }
  const ticket = 'q'.repeat(32)
  runInNewContext(await readFile(new URL('../public/sw.js', import.meta.url), 'utf8'), {
    URL,
    self,
    fetch: async (path, init) => {
      checks.push(path)
      assert.equal(init.cache, 'no-store')
      assert.equal(init.credentials, 'same-origin')
      assert.equal(init.redirect, 'error')
      assert.equal(init.headers['X-RC-Device'], 'fixture-device')
      if (path === '/api/v2/notifications') {
        assert.equal(init.headers['X-RC-Notification-Check'], undefined)
      } else {
        assert.equal(path, '/api/v2/notifications/open/' + ticket)
        assert.equal(init.headers['X-RC-Notification-Check'], 'display')
      }
      return { ok: allowed }
    },
  })
  let pending
  const waitUntil = (p) => {
    pending = p
  }
  const closed = []
  self.registration.getNotifications = async () =>
    ['Codex RC', 'Other', 'Codex RC'].map((title) => ({ title, close: () => closed.push(title) }))
  handlers.message({ data: 'rc-clear', waitUntil })
  await pending
  assert.deepEqual(closed, ['Codex RC', 'Codex RC'])
  function push(ticket, body) {
    handlers.push({ data: { json: () => ({ ticket, device: 'fixture-device', body }) }, waitUntil })
    return pending
  }
  await push(ticket, '有工具或操作等待审批')
  assert.equal(shown.length, 0)
  allowed = true
  await push(ticket, '任务已完成')
  assert.equal(shown[0].body, '任务已完成')
  assert.equal(shown[0].tag, ticket)
  assert.equal(checks.length, 2)
  await push('invalid', '无效通知')
  assert.equal(checks.length, 2)
  assert.equal(shown.length, 1)
  await push('', '测试通知')
  assert.equal(checks.at(-1), '/api/v2/notifications')
  assert.equal(shown[1].tag, 'test')
  handlers.notificationclick({ notification: { ...shown[0], close() {} }, waitUntil })
  await pending
  assert.deepEqual(opened, [scope + '#notice=' + ticket])
  // A notification from a previously installed worker also opens the root workspace.
  self.registration.scope = scope + 'central/'
  handlers.notificationclick({ notification: { ...shown[0], close() {} }, waitUntil })
  await pending
  assert.equal(opened.pop(), scope + '#notice=' + ticket)
  const calls = []
  const client = {
    url: scope + '?app=1',
    focus: async () => calls.push('focus'),
    postMessage: ({ type, ticket }) => calls.push(type, ticket),
  }
  self.clients.matchAll = async () => [
    { ...client, url: scope + 'other', focus: async () => calls.push('wrong') },
    { ...client, url: scope + 'central/other', focus: async () => calls.push('wrong') },
    { ...client, url: 'https://other.invalid/central/', focus: async () => calls.push('wrong') },
    { ...client, url: scope + 'central/', frameType: 'nested', focus: async () => calls.push('wrong') },
    {
      ...client,
      focus: async () => {
        throw new Error('closed')
      },
    },
    client,
    client,
  ]
  handlers.notificationclick({ notification: { ...shown[0], close() {} }, waitUntil })
  await pending
  assert.deepEqual(calls, ['focus', 'rc-open-notice', ticket])
  handlers.notificationclick({ notification: { data: { ticket: '' }, close() {} }, waitUntil })
  await pending
  assert.deepEqual(calls, ['focus', 'rc-open-notice', ticket, 'focus'])
  assert.equal(opened.length, 1)
  assert.equal(checks.length, 3, 'Opening an existing notification must not repeat the display check')
})
