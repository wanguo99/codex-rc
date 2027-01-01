// Two independent synthetic operation IDs. Hold only the second read response.
import assert from 'node:assert/strict'
import { mode, narrow, button, fixture, pair, check } from './registry_fixture.mjs'
import { selected, firstText, lostText, permit, turn, open, message, matches } from './delivery_fixture.mjs'
import { until } from './interaction_pair.mjs'

const buffer = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC',
  'base64',
)
const png = 'data:image/png;base64,' + buffer.toString('base64')
let ready
const ids = new Set()
function restrict(req) {
  if (req.method() !== 'POST') return permit(req)
  const expected = ready
  ready = null
  if (!expected || req.url() !== selected + '/messages' || req.headers()['x-rc-device'] !== expected.device)
    return false
  const body = req.postDataJSON()
  if (!message(body, expected.text, expected.turnId) || ids.has(body.operationId)) return false
  ids.add(body.operationId)
  return !body.files && body.images?.length === 1 && body.images[0] === png
}
async function run(page, _, activate) {
  let chooserCount = 0
  page.on('filechooser', () => chooserCount++)
  const ctx = await open(page, activate)
  const { input, send, sent, writes, session } = ctx
  async function post(text, turnId) {
    const [chooser] = await Promise.all([
      page.waitForEvent('filechooser'),
      activate(button(page, '添加附件')),
    ])
    await chooser.setFiles([{ name: 'only.png', mimeType: 'image/png', buffer }])
    await button(page, '预览图片 1').waitFor()
    await input.fill(text)
    ready = { text, turnId, device: session.deviceId }
    const [ack] = await Promise.all([page.waitForResponse(selected + '/messages'), activate(send)])
    return { ack, body: await ack.json() }
  }
  const requests = []
  function url(n) {
    return (
      selected +
      '/items/submitted-' +
      n +
      '?' +
      new URLSearchParams({ turnId: turn, archived: 'false', images: 'true', offset: '0' })
    )
  }
  page.on('request', (req) => {
    if (req.url().startsWith(selected + '/items/') && req.method() === 'GET') requests.push(req.url())
  })
  let firstRead
  page.on('response', (response) => {
    if (response.url() === url(1) && response.status() === 404) firstRead = response
  })
  const first = await post(firstText, null)
  if (mode === 'rust') {
    await button(page.locator('.message.user').filter({ hasText: firstText }), '发送失败').waitFor()
    check(
      'FE6.Rust.delivery.images.blocked',
      first.ack.status() === 422 &&
        first.ack.headers()['x-rc-stub'] === 'true' &&
        first.body.code === 'NOT_IMPLEMENTED' &&
        first.body.phase === 'before_dispatch' &&
        chooserCount === 1 &&
        ids.size === 1 &&
        writes.length === 1 &&
        !requests.length,
      'Rust 真实图片输入拒绝，未发送原生消息或回读缩略图。不能据此确认发送完成后的本地保留或替换',
    )
    return
  }
  const thumb = (n) => sent(n).locator('.attachment-thumb img')
  const retained = async () =>
    (await thumb(1).count()) === 1 &&
    (await thumb(1).getAttribute('src')) === png &&
    !(await button(sent(1), '图片暂不可用 · 重试').count())
  await sent(1).waitFor()
  await until(async () => requests.length >= 1)
  await until(async () => Boolean(firstRead))
  assert.equal(await firstRead.finished(), null)
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  )
  check(
    'W16-110',
    first.ack.ok() &&
      matches(first.body, writes[0].operationId) &&
      writes.length === 1 &&
      requests.length === 1 &&
      requests[0] === url(1) &&
      (await retained()),
    '第一张合成 PNG 已回显。异号原生条目引发真实 H094 404，首条消息仍显示原 PNG，不提供重试按钮',
  )
  const gate = Promise.withResolvers()
  let jpeg
  await page.route(
    url(2),
    async (route) => {
      const response = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
      const body = await response.json()
      if (response.ok() && body.images?.length === 1 && body.images[0]?.startsWith('data:image/jpeg;base64,'))
        jpeg = body.images[0]
      await gate.promise
      await route.fulfill({ response })
    },
    { times: 1 },
  )
  let second, prior
  try {
    second = await post(lostText, turn)
    await sent(2).waitFor()
    await until(async () => requests.length >= 2)
    await until(async () => !!jpeg)
    prior = await thumb(2).getAttribute('src')
  } finally {
    gate.resolve()
  }
  assert.ok(jpeg)
  await until(
    async () =>
      (await thumb(2).getAttribute('src')) === jpeg &&
      (await thumb(2).evaluate((el) => el.naturalWidth === 1 && el.naturalHeight === 1)),
  )
  check(
    'W16-111',
    second.ack.ok() &&
      matches(second.body, writes[1].operationId) &&
      ids.size === 2 &&
      chooserCount === 2 &&
      writes.length === 2 &&
      requests.length === 2 &&
      requests[1] === url(2) &&
      prior === png &&
      (await retained()) &&
      !(await button(sent(2), '图片暂不可用 · 重试').count()),
    '第二次显式发送新操作号。延迟交付真实 H094 成功响应，第二条原 PNG 被同一条目的完整 JPEG 替换，第一条仍保留 PNG。仅验证可见替换，不推断垃圾回收',
  )
}
await pair(() => fixture(narrow, run, restrict))
