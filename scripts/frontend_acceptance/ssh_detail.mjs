// Helpers for the isolated, owner-scoped connection scenarios. Each target
// supplied over the pipe must also be visible in the signed-in owner's list.
import assert from 'node:assert/strict'
import { api, button, login, origin, password, syntheticSSH } from './registry_fixture.mjs'

export const list = api + 'targets'
export const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })
export const hidden = (element) => element.waitFor({ state: 'detached' })
export const once = (page, url, method = 'GET') =>
  page.waitForResponse((r) => r.url() === url && r.request().method() === method)

// A verified offline card reads H079 on mount. Opening details cancels that
// read, possibly after its headers arrived. Keep the first new request for each
// endpoint so a later poll cannot silently satisfy a failed detail read.
async function readDetails(page, trigger, status, credentials, activate) {
  await trigger.waitFor()
  const first = new Map()
  const capture = (request) => {
    const url = request.url()
    if (request.method() === 'GET' && (url === status || url === credentials) && !first.has(url))
      first.set(url, request)
  }
  const response = (url) => page.waitForResponse((r) => r.request() === first.get(url))
  page.on('request', capture)
  try {
    return await Promise.all([response(status), response(credentials), activate(trigger)])
  } finally {
    page.off('request', capture)
  }
}

export async function connections(page, activate) {
  await page.goto(origin)
  const initial = once(page, list)
  const who = await login(page, 'admin', password, activate)
  const items = (await (await initial).json()).items
  const panel = dialog(page, '连接管理')
  const detail = dialog(page, '连接详情')
  const shortcut = button(page, '前往连接管理')
  const close = async () => {
    await activate(button(detail, '关闭连接详情'))
    await hidden(detail)
  }
  const targets = syntheticSSH.map((host) => {
    const target = items.find((v) => v.label === host.label)
    assert.ok(target?.id && host.address === '127.0.0.1' && host.port > 1024)
    const root = list + '/' + encodeURIComponent(target.id)
    const card = panel.locator('.environment-card[data-environment-id=' + JSON.stringify(target.id) + ']')
    const state = card.locator('.device-state')
    const status = root + '/status'
    const credentials = root + '/credentials'
    const open = async () => {
      const [read, keys] = await readDetails(page, button(card, '详情'), status, credentials, activate)
      assert.ok(read.ok() && keys.ok())
      const live = await read.json()
      assert.ok(
        live.targetId === target.id &&
          live.binding.hostFingerprint === host.fingerprint &&
          live.binding.port === host.port,
      )
      await detail.locator('.connection-detail-state[data-state="' + live.state + '"]').waitFor()
      return { live, keys: await keys.json() }
    }
    const disconnect = async () => {
      const confirm = dialog(page, '断开连接')
      const [snapshot] = await Promise.all([once(page, status), activate(button(card, '断开'))])
      const { connectionEpoch } = await snapshot.json()
      assert.ok(connectionEpoch)
      const [response] = await Promise.all([
        once(page, root + '/disconnect', 'POST'),
        activate(button(confirm, '断开连接')),
      ])
      assert.ok(response.ok() && response.request().postDataJSON().connectionEpoch === connectionEpoch)
      assert.ok((await response.json()).manuallyDisconnected)
      await card.locator('.device-state[data-state="offline"]').waitFor()
    }
    return { target, host, root, card, state, status, credentials, open, disconnect }
  })
  assert.equal(targets.length, items.length)
  return { who, targets, panel, detail, shortcut, close }
}
