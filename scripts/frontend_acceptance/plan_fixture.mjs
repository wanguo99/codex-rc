// Fixtures use one selected synthetic active session. Only GET, login and
// same-session reading are needed unless a test names an exact extra write.
import assert from 'node:assert/strict'
import { once } from 'node:events'
import { createConnection } from 'node:net'
import { api, origin, login, password, mode, button } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const socketPath = process.env.RC_STAGE_FIXTURE_SOCKET
delete process.env.RC_STAGE_FIXTURE_SOCKET
export const rust = mode === 'rust'
// Archived FE11 runs keep their Rust counterexamples. Only the explicit
// FE13 checklist runner can opt into the current positive contract.
export const legacyPlan = rust && process.env.RC_FE13_PLAN !== 'current'
export const exact = (root, name) => root.getByText(name, { exact: true })
export const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })
export const reader = readerAccess()
export async function signal(step) {
  const socket = createConnection(socketPath)
  try {
    const reply = once(socket, 'data', { signal: AbortSignal.timeout(8000) })
    socket.write(step + '\n')
    assert.equal((await reply)[0].toString(), '+')
  } finally {
    socket.destroy()
  }
}
export async function selectActive(page, activate, before = () => {}) {
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const t = (await (await initial).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(t.id)
  const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
  const raw = await row.getAttribute('data-thread-id')
  const path = reader.select(base, raw)
  const plan = dialog(page, '工作计划')
  const goal = dialog(page, '任务目标')
  const header = button(page.locator('.chat-header'), '工作计划')
  const transcript = page.locator('.chat .transcript')
  const h088 = path + '/details?section='
  const requests = []
  page.on('request', (q) => requests.push(q))
  const control = path + '/control'
  await before({ path, base, raw, control, deviceId })
  const [response, settings] = await Promise.all([
    page.waitForResponse((r) => r.url().startsWith(path + '/transcript?') && r.ok()),
    page.waitForResponse((r) => r.url() === control && r.ok()),
    activate(row.locator('.thread-row')),
  ])
  const snapshot = await response.json()
  const epoch = snapshot.epoch
  await exact(transcript, 'alpha paired message').waitFor()
  assert.ok(epoch && raw && deviceId && t.id)
  async function read(key, fire) {
    const [r] = await Promise.all([page.waitForResponse(h088 + key, { timeout: 18000 }), fire()])
    const data = await r.json()
    assert.ok(
      r.ok() &&
        !r.headers()['x-rc-stub'] &&
        r.request().method() === 'GET' &&
        r.request().headers()['x-rc-device'] === deviceId &&
        data.epoch === epoch &&
        data.targetId === t.id &&
        data.threadId === raw &&
        data.thread.id === raw,
    )
    return data
  }
  return {
    path,
    base,
    raw,
    target: t.id,
    epoch,
    deviceId,
    plan,
    goal,
    header,
    transcript,
    h088,
    requests,
    read,
    control,
    settings: await settings.json(),
  }
}
