// The workspace fixture already owns login, workspace events and command detection.
// Replace only one synthetic target's management endpoints.
import assert from 'node:assert/strict'
import { loggedIn } from './logged-in.mjs'

export const button = (root, name) => root.getByRole('button', { name, exact: true })
export const field = (root, name) => root.getByLabel(name, { exact: true })
export const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })
export const stub = { headers: { 'X-RC-Stub': 'true' } }
export const saved = { revision: 'cbfa86e8-dd31-4222-b44e-453745fffbea', updatedAt: 1 }
export const key = (revision, dedicated = true) => ({
  kind: dedicated ? 'dedicated' : 'public_only',
  revision,
  hasPrivateKey: dedicated,
  publicKey: 'ssh-ed25519 fixture-public-' + revision,
  fingerprint: 'fixture-' + revision,
})

export function connectionPanel(run, state = 'offline', fixture = loggedIn) {
  return fixture(async (context) => {
    const { page, controls, commandWrites, lifecycleWrites } = context
    page.setDefaultTimeout(9000)
    const status = {
      targetId: 'east',
      state,
      binding: {
        targetId: 'east',
        address: '192.0.2.42',
        port: 22,
        linuxUser: 'test',
        hostFingerprint: 'fixture-host',
      },
      errorCode: null,
      connectionEpoch: state === 'online' ? 'east-epoch' : null,
      operationId: null,
    }
    const credentials = { active: null, candidate: null, savedPassword: null, canRememberPassword: true }
    const reads = { credentials: 0, status: 0 }
    const writes = []
    const hooks = {}
    const panel = dialog(page, '连接管理')
    const card = panel.locator('[data-environment-id="east"]')
    const details = dialog(page, '连接详情')
    const method = details.getByLabel('SSH 认证方式')
    const verify = button(details, '验证并连接')
    const close = button(details, '关闭连接详情')
    const open = async () => {
      if (!(await panel.isVisible())) await button(page, '连接管理').click()
      await button(card, '详情').click()
      await details.waitFor()
    }
    if (state !== 'online') controls.setTargetConnection('east', state)
    await page.route(
      /\/api\/v2\/targets\/east(?:\/(?:status|credentials(?:\/[^?]+)?|saved-password|connect|disconnect|reconnect|recovery))?(?:\?.*)?$/,
      async (route) => {
        const request = route.request()
        const url = new URL(request.url())
        const path = url.pathname.slice('/api/v2/targets/east'.length)
        if (request.method() === 'GET') {
          if (path === '/credentials' || path === '/status') {
            const name = path.slice(1)
            const count = ++reads[name]
            const json = name === 'status' ? status : credentials
            return route.fulfill((await hooks[name]?.(count)) ?? { json })
          }
          return route.fallback()
        }
        const body = request.postDataJSON()
        const event = {
          path,
          method: request.method(),
          keys: Object.keys(body ?? {}).sort(),
          operationId: body?.operationId,
        }
        writes.push(event)
        const response = await hooks.write?.(event, body, url)
        return route.fulfill(response ?? { status: 409, json: { detail: '测试拒绝操作' } })
      },
    )
    await run({
      ...context,
      status,
      credentials,
      hooks,
      reads,
      writes,
      panel,
      card,
      details,
      open,
      method,
      verify,
      close,
    })
    assert.equal(commandWrites.length + lifecycleWrites.length, 0)
  })
}
