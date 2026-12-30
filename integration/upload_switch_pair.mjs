// Run only through upload_switch_probe.py. The original HTTP response stays at
// the service boundary. Listen for actual browser events, never replace abort.
import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import { stage, until } from './interaction_pair.mjs'
import { readerAccess } from './reader_fixture.mjs'
import {
  api,
  button,
  check,
  fixture,
  login,
  mode,
  narrow,
  origin,
  pair,
  password,
} from './registry_fixture.mjs'

const readers = [readerAccess(), readerAccess()]
const binary = (name, data) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from(data) })
const first = binary('original.bin', 'synthetic-first-file')
const second = binary('next.bin', 'synthetic-second-file')
const oldDraft = '原会话的未发送草稿'
const newDraft = '另一会话的新草稿'
let expected
let attempts = 0

function permit(req) {
  if (readers.some((reader) => reader.permit(req))) return true
  if (req.method() !== 'POST' || !new URL(req.url()).pathname.endsWith('/project-files')) return false
  attempts++
  if (
    attempts !== 1 ||
    !expected ||
    req.url() !== expected.url ||
    req.headers()['x-rc-device'] !== expected.device ||
    req.headers()['x-rc-file-name'] !== first.name ||
    req.headers()['content-type'] !== first.mimeType
  )
    return false
  expected = null
  return true
}

function observe() {
  const send = XMLHttpRequest.prototype.send
  const records = (window.uploadEvents = [])
  XMLHttpRequest.prototype.send = function (file) {
    if (file instanceof File) {
      const row = { name: file.name, events: [] }
      records.push(row)
      for (const event of ['abort', 'load', 'error', 'timeout', 'loadend'])
        this.addEventListener(event, () => row.events.push(event))
    }
    return Reflect.apply(send, this, arguments)
  }
}

async function run(page, writes, activate) {
  assert.equal(mode, 'python')
  const targets = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const identity = await login(page, 'admin', password, activate)
  const { items } = await (await targets).json()
  assert.equal(items.length, 1)
  const [target] = items
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const names = ['alpha current', 'alpha second']
  const rows = names.map((name) =>
    page.locator('.thread-entry').filter({ has: page.getByText(name, { exact: true }) }),
  )
  await rows[1].waitFor()
  const ids = await Promise.all(rows.map((row) => row.getAttribute('data-thread-id')))
  const paths = ids.map((id, i) => readers[i].select(base, id))
  const editor = page.getByLabel('会话消息输入', { exact: true })
  const more = page.locator('.attachment-upload-toggle')
  const file = button(page, '移除文件 draft.txt')
  const progress = page.locator('.project-upload-progress')
  const restore = button(page, '恢复上次草稿')
  const notice = page.getByRole('status').filter({ hasText: /original\.bin|next\.bin|已上传到工程目录/ })
  const clean = async () =>
    !(await progress.count()) &&
    !(await notice.count()) &&
    !(await restore.count()) &&
    (await more.isEnabled())
  const events = async (...types) => {
    const records = await page.evaluate(() => window.uploadEvents)
    return records.length === 1 && records[0].name === first.name && records[0].events.join() === types.join()
  }
  async function select(i) {
    const back = button(page, '返回会话列表')
    if (narrow && (await back.isVisible())) await activate(back)
    const [reply] = await Promise.all([
      page.waitForResponse((r) => r.url() === paths[i] + '/control' && r.ok()),
      activate(rows[i].locator('.thread-row')),
    ])
    const current = await reply.json()
    assert.equal(current.targetId, target.id)
    assert.equal(current.thread.id, ids[i])
    assert.ok(current.epoch && current.thread.canSend)
    await page.locator('.chat-header h2').filter({ hasText: names[i] }).waitFor()
    await page.locator('.attachment-upload-toggle:enabled').waitFor()
    await until(() => editor.isEditable())
    return current.epoch
  }
  async function pick(control, files) {
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), activate(control)])
    assert.ok(chooser.isMultiple())
    await chooser.setFiles(files)
  }

  const epoch = await select(0)
  await editor.fill(oldDraft)
  await pick(button(page, '添加附件'), [
    { name: 'draft.txt', mimeType: 'text/plain', buffer: Buffer.from('合成内联草稿') },
  ])
  await file.waitFor()
  check(
    'INT.uploadSwitch.original',
    ids.every(Boolean) && ids[0] !== ids[1] && (await editor.inputValue()) === oldDraft && !attempts,
    '同一临时目标下两个独立会话，首个会话已有文字和内联附件',
  )
  await page.evaluate(observe)
  expected = {
    device: identity.deviceId,
    url: paths[0] + '/project-files?connectionEpoch=' + encodeURIComponent(epoch),
  }
  await activate(more)
  await pick(button(page, '上传到工程目录'), [first, second])
  await progress.filter({ hasText: '1/2 · original.bin' }).waitFor()
  await stage('stored')
  let otherEpoch
  try {
    check(
      'INT.uploadSwitch.held',
      !expected &&
        attempts === 1 &&
        (await events()) &&
        (await progress.isVisible()) &&
        (await more.isDisabled()),
      '服务已生成原始 201 且首件字节落在原目录，浏览器仍等待首件，无第二件',
    )
    otherEpoch = await select(1)
    const blank = (await editor.inputValue()) === '' && !(await file.count())
    await editor.fill(newDraft)
    check(
      'INT.uploadSwitch.switched',
      otherEpoch === epoch && blank && (await clean()) && (await events('abort', 'loadend')),
      '同代次切到另一可编辑会话，首件 XHR 触发中止和结束，进度及旧稿均已撤下',
    )
  } finally {
    // Release the same ASGI messages even if a preceding assertion failed.
    await stage('release')
  }
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
  check(
    'INT.uploadSwitch.afterRelease',
    (await clean()) &&
      (await editor.inputValue()) === newDraft &&
      !(await file.count()) &&
      (await events('abort', 'loadend')) &&
      attempts === 1,
    '服务放行后新稿保留，页面未收到旧完成事件，未显示上传提示或继续传输',
  )
  const returned = await select(0)
  await file.waitFor()
  check(
    'INT.uploadSwitch.returned',
    returned === epoch && (await editor.inputValue()) === oldDraft && (await clean()),
    '切回原会话，原文字及内联附件仍在，无旧传输进度或提示',
  )
  const revisit = await select(1)
  await until(async () => (await editor.inputValue()) === newDraft)
  await wait(1000)
  await stage('finish')
  check(
    'INT.uploadSwitch.noReplay',
    revisit === epoch &&
      (await editor.inputValue()) === newDraft &&
      !(await file.count()) &&
      (await clean()) &&
      (await events('abort', 'loadend')) &&
      attempts === 1 &&
      writes.filter((url) => url.includes('/project-files?')).length === 1 &&
      !writes.some((url) => /\/(messages|interrupt|responses)$/.test(url)),
    '再回另一会话并观察一秒，保持独立新稿，无第二件请求、补发和消息动作',
  )
}

await pair(() => fixture(narrow, run, permit))
