import { shell, button } from './harness.mjs'

export const binding = {
  linuxUser: 'fixture',
  address: '192.0.2.37',
  port: 22,
  hostFingerprint: 'synthetic-host',
}
export const getTarget = (id, state = 'offline') => ({
  id,
  label: id,
  manageable: true,
  status: 'unconfigured',
  role: 'owner',
  kind: 'ssh',
  connectionState: state,
  configRevision: 4,
})

export async function connection(t, options = {}) {
  const fx = await shell(t, { user: 'fixture' })
  const { page, origin } = fx
  const target = getTarget('lab', options.state)
  const targets = options.empty ? [] : [target, ...(options.others ?? [])]
  const status = {
    targetId: target.id,
    binding,
    state: target.connectionState,
    connectionEpoch: 'e1',
    recoveryRevision: 7,
    recoveryPolicy: 'disabled',
    ...options.status,
  }
  const keys = {
    active: null,
    candidate: null,
    canRememberPassword: true,
    savedPassword: null,
    ...options.keys,
  }
  const writes = [],
    reads = []
  const data = {}
  await page.route('**/api/v2/targets', (r) => r.fulfill({ json: { items: targets } }))
  await page.route('**/api/v2/{approved-bindings,environment-requests,enrollment-policy}', (r) =>
    r.fulfill({
      json: { items: [], selfService: true, directOnly: true },
    }),
  )
  await page.route(/\/api\/v2\/targets\/lab(?:\/.*)?$/, async (r) => {
    const request = r.request()
    const url = new URL(request.url())
    const path = url.pathname.slice('/api/v2/targets/lab/'.length)
    const method = request.method()
    const json = (value) => r.fulfill({ json: value })
    if (method === 'GET') {
      reads.push(path)
      if (path === 'status') {
        if (data.hold) await data.hold.promise
        if (data.statusError) return r.fulfill({ status: 400, json: { detail: data.statusError } })
        return json(status)
      }
      if (path === 'credentials') return json(keys)
      return r.fulfill({ status: 404, json: { detail: 'fixture' } })
    }
    const body = method === 'DELETE' ? {} : request.postDataJSON()
    writes.push({ path, method, body, search: url.search })
    if (path === 'credentials') {
      keys.active = {
        revision: 'key-revision',
        publicKey: body.publicKey ?? 'example-generated',
        hasPrivateKey: !body.publicKey,
      }
      return json(keys.active)
    }
    if (path === 'credentials/rotate') {
      keys.candidate = { id: 'candidate', revision: 'candidate-revision', publicKey: 'example-candidate' }
      return json(keys.candidate)
    }
    if (path === 'credentials/candidates/candidate') keys.candidate = null
    if (path === 'saved-password') keys.savedPassword = null
    if (path === 'recovery') {
      status.recoveryPolicy = body.policy
      status.recoveryRevision++
    }
    if (path === 'connect' && body.method === 'candidate') {
      keys.active = { ...keys.candidate, hasPrivateKey: true }
      keys.candidate = null
    }
    if (!path && method === 'PATCH') target.label = body.label
    if (!path && method === 'DELETE') targets.shift()
    return json(status)
  })
  await page.goto(origin)
  const open = button(page, '连接管理')
  await open.click()
  const panel = page.getByRole('dialog', { name: '连接管理' })
  const row = panel.locator('[data-environment-id="lab"]')
  const box = page.getByRole('dialog', { name: '连接详情', exact: true })
  const details = async () => {
    await button(row, '详情').click()
    await box.locator('.connection-detail-state').waitFor()
  }
  await panel.locator('.enrollment-toggle:enabled').waitFor()
  return { ...fx, open, panel, row, box, details, writes, reads, data, status, keys, target }
}
