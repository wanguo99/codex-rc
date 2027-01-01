// Each run writes one prompt, sends its text exactly once, and leaves a local
// draft with two unrelated attachments. Only the stale variant changes GETs.
import assert from 'node:assert/strict'
import { isDeepStrictEqual as same } from 'node:util'
import { api, narrow, button, field, fixture, pair, check } from './registry_fixture.mjs'
import { selected, firstText, permit, open, message, matches, journal } from './delivery_fixture.mjs'

const variant = process.env.RC_TASK_SCENARIO
const endpoint = api + 'prompts'
const initial = { revision: 0, items: [] }
const saved = { revision: 1, items: [firstText] }
const draft = 'local unsent draft'
const png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC'
let maySave = false,
  maySend = false

function protect(req) {
  if (req.method() === 'PUT') {
    if (!maySave || req.url() !== endpoint || !same(req.postDataJSON(), { ...initial, items: saved.items }))
      return false
    maySave = false
    return true
  }
  if (!permit(req)) return false
  if (req.method() !== 'POST') return true
  if (!maySend || req.url() !== selected + '/messages' || req.postDataJSON().text !== firstText) return false
  maySend = false
  return true
}
async function attach({ page, activate, input, send }) {
  await input.fill(draft)
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), activate(button(page, '添加附件'))])
  await chooser.setFiles([
    { name: 'local.png', mimeType: 'image/png', buffer: Buffer.from(png, 'base64') },
    { name: 'local.txt', mimeType: 'text/plain', buffer: Buffer.from('private test attachment') },
  ])
  const file = button(page, '移除文件 local.txt')
  const image = page.getByAltText('待发送图片', { exact: true })
  await file.waitFor()
  await image.waitFor()
  await send.waitFor()
  return async () =>
    (await file.isVisible()) &&
    (await image.isVisible()) &&
    (await image.getAttribute('src')) === 'data:image/png;base64,' + png &&
    (await input.inputValue()) === draft
}

async function library({ page, activate }) {
  const panel = page.getByRole('dialog', { name: '常用提示词', exact: true })
  const choice = panel.locator('.template-choice')
  const add = panel.locator('.template-add')
  const edit = field(panel, '新的常用提示词')
  const issue = panel.getByRole('alert').filter({ hasText: '提示词暂不可用，请重新读取。' })
  const wait = (method) =>
    page.waitForResponse((r) => r.url() === endpoint && r.request().method() === method)
  const show = () => activate(button(page, '常用提示词'))
  const close = () => activate(button(panel, '关闭常用提示词'))
  const [reply] = await Promise.all([wait('GET'), show()])
  assert.ok(reply.ok() && same(await reply.json(), initial))
  await activate(add)
  await edit.fill(firstText)
  maySave = true
  const [stored] = await Promise.all([wait('PUT'), activate(button(panel, '添加'))])
  await edit.waitFor({ state: 'detached' })
  await choice.waitFor()
  assert.ok(stored.ok() && !maySave && same(await stored.json(), saved))
  return { panel, choice, add, show, close, issue, wait }
}

async function unavailable({ page, activate, writes }, ui) {
  const { panel, choice, add, issue, close, show, wait } = ui
  let reads = 0
  page.on('request', (req) => {
    if (req.url() === endpoint && req.method() === 'GET') reads++
  })
  async function fail(trigger, malformed = false) {
    await page.route(
      endpoint,
      async (route) => {
        if (route.request().method() !== 'GET') return route.abort()
        const original = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
        assert.ok(original.ok() && same(await original.json(), saved))
        if (malformed) await route.fulfill({ status: 200, json: { revision: -1, items: ['wrong'] } })
        else await route.fulfill({ status: 403, json: { detail: 'fixture' } })
      },
      { times: 1 },
    )
    const before = reads
    const [reply] = await Promise.all([wait('GET'), trigger()])
    await issue.waitFor()
    return (
      reads === before + 1 &&
      reply.status() === (malformed ? 200 : 403) &&
      (await add.isDisabled()) &&
      (await button(panel, '移除常用提示词').isDisabled()) &&
      (await button(panel, '清空常用提示词').isDisabled()) &&
      (await choice.textContent().then((t) => t.trim() === firstText)) &&
      writes.length === 0
    )
  }
  await close()
  check('W15-125', await fail(show), '实读后受控改为拒绝，显示重读提示并锁定增删和清空，未产生消息')
  const again = () => activate(button(issue, '重新读取'))
  check('W15-126', await fail(again, true), '实读后受控替换为负修订快照，保留已知词条并禁止管理')
  const before = reads
  const [reply] = await Promise.all([wait('GET'), again()])
  await issue.waitFor({ state: 'detached' })
  await panel.locator('.template-add:enabled').waitFor()
  check(
    'W15-127',
    reply.ok() &&
      same(await reply.json(), saved) &&
      reads === before + 1 &&
      (await button(panel, '移除常用提示词').isEnabled()) &&
      (await choice.isVisible()) &&
      !writes.length,
    '受控异常后手动重读一次，当前账号服务端快照真实恢复，错误消失且允许维护',
  )
  await close()
  assert.ok(await fail(show))
}

async function run(page, history, activate) {
  const ctx = await open(page, activate)
  const retained = await attach(ctx)
  assert.ok(await retained())
  const ui = await library(ctx)
  const { choice, panel } = ui
  if (variant === 'stale') await unavailable(ctx, ui)
  assert.ok((await choice.getAttribute('aria-disabled')) === 'false' && ctx.writes.length === 0)
  let registered = false
  const messages = selected + '/messages'
  await page.route(
    messages,
    async (route) => {
      if (!protect(route.request())) return route.abort()
      registered = await journal(page, route.request().postDataJSON().operationId)
      await route.continue()
    },
    { times: 1 },
  )
  const key = variant === 'enter' ? 'Enter' : variant === 'space' ? 'Space' : null
  if (key) {
    await choice.focus()
    assert.ok(await choice.evaluate((el) => el === document.activeElement))
  }
  const response = page.waitForResponse(messages)
  maySend = true
  if (key) await choice.press(key)
  else await activate(choice)
  const answer = await response
  await panel.waitFor({ state: 'detached' })
  await ctx.sent(1).waitFor()
  await ctx.stop.waitFor()
  const [data] = ctx.writes
  const ok =
    answer.ok() &&
    registered &&
    !maySend &&
    ctx.writes.length === 1 &&
    message(data, firstText, null) &&
    !data.files &&
    !data.images &&
    matches(await answer.json(), data.operationId) &&
    (await retained()) &&
    history.filter((url) => url === endpoint).length === 1 &&
    (await ctx.sent(1).count()) === 1
  if (variant === 'stale') {
    check('W15-154', ok, '重读受控失败后仍可发送已知词条一次，未用异常文本且未附带输入区草稿、图片和文件')
  } else {
    const id = key === 'Enter' ? 'W15-151' : key ? 'W15-152' : narrow ? 'W15-150' : 'W15-149'
    check(
      id,
      ok,
      (key || (narrow ? '轻触' : '鼠标点击')) +
        ' 选择提示词，弹窗收起，仅发送选定文本一次，原草稿和两种附件保留',
    )
  }
}
await pair(() => fixture(narrow, run, protect))
