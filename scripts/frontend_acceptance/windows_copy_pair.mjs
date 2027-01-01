// The clipboard is memory-only. No host, command, PTY or physical clipboard is used.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  narrow,
  mode,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { observe } from './copy_observer.mjs'

const access = readerAccess()
async function run(page, writes, activate) {
  assert.equal(mode, 'python')
  await page.goto(origin)
  const read = page.waitForResponse(api + 'targets')
  const actor = await login(page, 'admin', password, activate)
  const { items } = await (await read).json()
  assert.equal(items.length, 1)
  const target = items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('Copy fixture', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  assert.ok(target.manageable && target.connectionState === 'online' && thread === 'test-thread')
  access.select(base, thread)
  await activate(row.locator('.thread-row'))
  await page.getByLabel('会话消息输入', { exact: true }).waitFor()
  await activate(button(page, '当前会话更多操作'))
  const dialog = page.getByRole('dialog', { name: '会话管理', exact: true })
  const common = dialog.getByRole('region', { name: '常用操作', exact: true })
  const copy = button(common, '复制终端恢复命令')
  await copy.waitFor()
  await page.evaluate(observe, { base, thread, windows: true })
  await page.evaluate(() => window.startCopy(null))
  const [verified] = await Promise.all([page.waitForResponse(auth + 'session'), activate(copy)])
  await dialog.getByText('已复制终端恢复命令', { exact: true }).waitFor()
  const state = await page.evaluate(() => window.copyObservation())
  const session = await verified.json()
  check(
    narrow ? 'W07-165' : 'W07-148',
    session.authenticated &&
      session.deviceId === actor.deviceId &&
      state.copies === 1 &&
      state.correct &&
      state.consistent &&
      state.events.join() === 'status,pending,identity,copy' &&
      (await dialog.isVisible()) &&
      writes.every((x) => x === auth + 'login' || x.startsWith(base + '/')),
    'Python 合成 Windows 默认端点，经真实 H079、同代次 H070 和同设备 H027 核验后，常用区向内存剪贴板交付一次带原号的默认恢复文本。未连接 SSH 或执行命令',
  )
}
await pair(() => fixture(narrow, run, access.permit))
