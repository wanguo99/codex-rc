import assert from 'node:assert/strict'
import { api, origin, mode, narrow, button, fixture, pair, check } from './registry_fixture.mjs'
import { open, permit, selected, epoch } from './delivery_fixture.mjs'
import { stage } from './interaction_pair.mjs'

let device, url, single
function allow(req) {
  if (req.method() !== 'POST') return permit(req)
  if (
    !single ||
    req.frame().page() !== single.page ||
    req.url() !== url ||
    req.headers()['x-rc-device'] !== device ||
    req.headers()['x-rc-file-name'] !== single.name ||
    req.headers()['content-type'] !== 'application/octet-stream'
  )
    return false
  single = null
  return true
}
const file = (name) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from('hold') })

async function run(page, writes, activate) {
  const ctx = await open(page, activate)
  device = ctx.session.deviceId
  url = selected + '/project-files?connectionEpoch=' + encodeURIComponent(epoch)
  let count = 0
  const chosen = () => count++
  page.on('filechooser', chosen)
  const sent = () => writes.filter((x) => x === url).length
  async function pick(p, name, batch) {
    assert.ok(!single)
    await activate(p.locator('.attachment-upload-toggle'))
    const [picker] = await Promise.all([p.waitForEvent('filechooser'), activate(button(p, '上传到工程目录'))])
    single = { page: p, name }
    await picker.setFiles(batch ? [file(name), file('never.bin')] : [file(name)])
  }
  async function reject(name, code, reason) {
    const notice = page.getByRole('status').filter({ hasText: '已完成 0/2，已停止 · ' + name + ' · ' })
    const reply = page.waitForResponse(url)
    await pick(page, name, true)
    const real = await reply
    const data = await real.json()
    await notice.waitFor()
    const text = await notice.innerText()
    const message =
      mode === 'rust'
        ? real.status() === 422 &&
          real.headers()['x-rc-stub'] === 'true' &&
          data.code === 'NOT_IMPLEMENTED' &&
          data.phase === 'before_dispatch'
        : real.status() === code &&
          real.headers()['x-rc-stub'] !== 'true' &&
          data.detail === reason &&
          text.includes(reason)
    return (
      message &&
      !single &&
      sent() === count &&
      !ctx.writes.length &&
      !(await page.locator('.project-upload-progress').count()) &&
      (await page.locator('.attachment-upload-toggle').isEnabled())
    )
  }
  const denied = await reject('denied.bin', 403, 'SSH 用户无权写入此工程目录。')
  if (mode === 'rust') {
    check(
      'FE6.Rust.upload.denial.blocked',
      denied && sent() === 1,
      'H101 仅返回真实 422 占位，停止于首项，没有写入临时 SFTP。未执行 Python 的拒绝、故障或并发分支',
    )
    return
  }
  check(
    'W16-208',
    denied && sent() === 1,
    '临时 SSH 拒绝独占创建，实际 H101 返回 403 并提示无权写入。停在第一项，未上传下一项',
  )
  const lost = await reject('failure.bin', 503, '工程文件上传未确认，请核对目标目录后重试。')
  check(
    'W16-211',
    lost && sent() === 2,
    '临时 SSH 在独占创建时报告传输故障，实际 H101 返回 503。提示核对目标目录并停止本批，未重发',
  )
  const peer = await page.context().newPage()
  let errors = 0
  peer.on('filechooser', chosen)
  peer.on('pageerror', () => errors++)
  const ready = peer.waitForResponse(api + 'auth/session')
  await peer.goto(origin)
  assert.equal((await (await ready).json()).deviceId, device)
  const row = peer.locator('.thread-entry').filter({ has: peer.getByText('alpha current', { exact: true }) })
  assert.equal(await row.getAttribute('data-thread-id'), ctx.control.thread.id)
  await activate(row.locator('.thread-row'))
  await peer.getByLabel('会话消息输入', { exact: true }).waitFor()
  const active = peer.waitForResponse(url)
  await pick(peer, 'held.bin', false)
  await stage('waiting')
  const progress = peer.locator('.project-upload-progress')
  let busy
  try {
    busy =
      (await progress.isVisible()) &&
      (await reject('busy.bin', 429, '工程文件上传繁忙，请稍后重试。')) &&
      (await progress.isVisible())
  } finally {
    await stage('finish')
  }
  const res = await active
  const data = await res.json()
  await peer.getByText('已上传到工程目录 · held.bin', { exact: true }).waitFor()
  check(
    'W16-210',
    busy &&
      res.status() === 201 &&
      data.name === 'held.bin' &&
      data.size === 4 &&
      sent() === 4 &&
      count === 4 &&
      !errors &&
      !ctx.writes.length,
    '同一真实回环目标。另一标签等待临时 SFTP 独占创建时，本标签 H101 实际返回 429 并停止本批。释放后前一文件单次落盘。未测全局四件并发上限',
  )
  await peer.close()
}
await pair(() => fixture(narrow, run, allow))
