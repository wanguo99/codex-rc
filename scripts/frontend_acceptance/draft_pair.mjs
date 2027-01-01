// A temporary registry, one target and two native accounts. No messages are permitted.
import { api, narrow, password, origin, button, login, fixture, pair, check } from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const readers = [readerAccess(), readerAccess()]
const original = '第一段未发送合成草稿'
const other = '第二段未发送合成草稿'
const editing = '复查中的新内容'
const png = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC',
  'base64',
)
const image = { name: 'fixture.png', mimeType: 'image/png', buffer: png }
const text = { name: 'draft.txt', mimeType: 'text/plain', buffer: Buffer.from('本页附件样本') }
const operations = new Set()
let next
function permit(req) {
  if (readers.some((r) => r.permit(req))) return true
  if (req.method() !== 'POST' || !next || req.url() !== next.url) return false
  const { epoch } = next
  next = null
  const body = req.postDataJSON()
  if (epoch) return Object.keys(body).join() === 'connectionEpoch' && body.connectionEpoch === epoch
  if (Object.keys(body).join() !== 'operationId' || !body.operationId || operations.has(body.operationId))
    return false
  operations.add(body.operationId)
  return true
}

async function run(page, writes, activate) {
  let picks = 0
  page.on('filechooser', () => picks++)
  const list = page.waitForResponse(api + 'targets')
  const settings = () =>
    page.waitForResponse(
      (r) =>
        r.request().method() === 'GET' &&
        r.url().startsWith(api + 'targets/') &&
        r.url().endsWith('/preferences') &&
        r.ok(),
    )
  const initial = settings()
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const targets = (await (await list).json()).items
  const target = targets[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const prefs = base + '/preferences'
  const first = await (await initial).json()
  const rows = ['alpha current', 'alpha second'].map((name) =>
    page.locator('.thread-entry').filter({ has: page.getByText(name, { exact: true }) }),
  )
  await rows[1].waitFor()
  const ids = await Promise.all(rows.map((r) => r.getAttribute('data-thread-id')))
  const paths = ids.map((id, i) => readers[i].select(base, id))
  const editor = page.getByLabel('会话消息输入', { exact: true })
  const add = button(page, '添加附件'),
    restore = button(page, '恢复上次草稿')
  const preview = button(page, '预览图片 1')
  const file = button(page, '移除文件 draft.txt')
  const onlyText = async (value) =>
    (await editor.inputValue()) === value &&
    !(await preview.count()) &&
    !(await page.locator('.attached-file').count())
  const hasDraft = async () =>
    (await editor.inputValue()) === original &&
    (await file.isVisible()) &&
    (await preview.locator('img').getAttribute('src')) === 'data:image/png;base64,' + png.toString('base64')
  const back = async () => {
    if (narrow && (await button(page, '返回会话列表').isVisible()))
      await activate(button(page, '返回会话列表'))
  }
  async function select(i, hold = false) {
    await back()
    await activate(rows[i].locator('.thread-row'))
    await page
      .locator('.chat-header h2')
      .filter({ hasText: i ? 'alpha second' : 'alpha current' })
      .waitFor()
    if (!hold) await page.locator('.attachment-upload-toggle:enabled').waitFor()
  }
  async function attach() {
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), activate(add)])
    await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))
    await chooser.setFiles([image, text])
    await preview.waitFor()
    await file.waitFor()
  }
  const transcript = page.waitForResponse((r) => r.url().startsWith(paths[0] + '/transcript?') && r.ok())
  const [reply] = await Promise.all([transcript, select(0)])
  const opened = await reply.json()
  const matched = (value, epoch) => !!value.scope && value.epoch === epoch && value.targetId === target.id
  check(
    'FE6.2.scope',
    targets.length === 1 &&
      !!opened.epoch &&
      opened.threadId === ids[0] &&
      ids[0] !== ids[1] &&
      matched(first, opened.epoch),
    '同一登录下两个原始会话号，初始偏好和会话代次一致',
  )
  await editor.fill(original)
  await attach()
  await select(1)
  check(
    'W15-095.other',
    (await onlyText('')) && !(await restore.count()),
    '同一目标下另一会话的空编辑区不带入文字、图片或文件',
  )
  async function recheck(withText) {
    const path = paths[0] + '/control'
    await hold(path)
    await select(0, true)
    const control = await heldRead()
    check(
      withText ? 'W15-096.text' : 'W15-096.attachments',
      control.targetId === target.id &&
        control.id === ids[0] &&
        control.epoch === (withText ? first : same).epoch &&
        control.attached &&
        (await onlyText('')) &&
        (await editor.isDisabled()) === withText,
      withText
        ? '暂缓交付当前会话真实控制响应，原草稿三类内容隐藏，文字输入禁用'
        : '仅有附件的原草稿复查期间仍可编辑文字，图片和文件未先行显示',
    )
    await releaseRead()
    await file.waitFor()
    await preview.waitFor()
  }
  await editor.fill(other)
  await recheck(true)
  check(
    'W15-095.return',
    (await hasDraft()) && (await editor.isEditable()) && picks === 1,
    '同代次切换并独立编辑后，原会话三类草稿仍在，图片内容一致',
  )
  await select(1)
  check('W15-095.separate', await onlyText(other), '另一会话保留独立文字且没有附件')
  await select(0)
  await file.waitFor()

  async function reconnect(epoch, label) {
    await back()
    if (narrow) await activate(button(page, '展开导航侧栏'))
    await activate(button(page, '连接管理'))
    const modal = (name) => page.getByRole('dialog', { name, exact: true })
    const panel = modal('连接管理')
    const card = panel.locator('.environment-card').filter({ hasText: 'alpha' })
    const [before] = await Promise.all([
      page.waitForResponse(base + '/status'),
      activate(button(card, '断开')),
    ])
    const known = await before.json()
    next = { url: base + '/disconnect', epoch }
    const [closing] = await Promise.all([
      page.waitForResponse(next.url),
      activate(button(modal('断开连接'), '断开连接')),
    ])
    const offline = await closing.json()
    await card.locator('.device-state[data-state="offline"]').waitFor()
    check(
      'FE6.2.disconnect.' + label,
      known.connectionEpoch === epoch &&
        closing.ok() &&
        offline.manuallyDisconnected &&
        offline.state === 'offline' &&
        !next,
      '用当前代次显式断开合成目标，等待服务与卡片同时离线',
    )
    next = { url: base + '/reconnect' }
    const pending = settings()
    const [opening] = await Promise.all([page.waitForResponse(next.url), activate(button(card, '连接'))])
    const reply = await opening.json()
    await card.locator('.device-state[data-state="online"]').waitFor()
    const [after] = await Promise.all([
      page.waitForResponse(base + '/status'),
      activate(button(card, '详情')),
    ])
    const latest = await after.json()
    await activate(button(modal('连接详情'), '关闭连接详情'))
    await activate(button(panel, '关闭管理面板'))
    const verified = await (await pending).json()
    check(
      'FE6.2.reconnect.' + label,
      opening.ok() &&
        !next &&
        reply.targetId === target.id &&
        latest.state === 'online' &&
        latest.targetId === target.id &&
        latest.connectionEpoch &&
        latest.connectionEpoch !== epoch &&
        matched(verified, latest.connectionEpoch),
      '显式重连同一目标，连接代次更新，偏好对应已读回的在线代次',
    )
    return verified
  }
  const same = await reconnect(first.epoch, 'same')
  await select(0)
  await restore.waitFor()
  check(
    'W15-102',
    same.epoch !== first.epoch &&
      same.scope === first.scope &&
      (await onlyText('')) &&
      (await restore.isEnabled()),
    '代次变化后同账号原会话只提供手动恢复入口，旧文本、图片和文件均未自动回填',
  )
  await attach()
  check(
    'W15-103.attachments',
    !(await restore.count()) && (await editor.inputValue()) === '',
    '新代次只有附件时恢复入口消失',
  )
  await select(1)
  await recheck(false)
  check(
    'W15-096.ready',
    (await editor.isEditable()) &&
      (await editor.inputValue()) === '' &&
      (await preview.isVisible()) &&
      (await file.isVisible()),
    '当前正确目标的控制回执交付后才重新显示两类附件',
  )
  await activate(button(page.locator('.attachment-preview'), '移除'))
  await activate(file)
  await restore.waitFor()
  check(
    'W15-103.empty',
    (await onlyText('')) && (await restore.isEnabled()),
    '原会话新草稿三类字段均清空后恢复入口重新可用',
  )
  // Hold the next real, authorized GET after the browser receives the
  // response. Neither the HTTP status nor the response body is replaced.
  async function hold(path) {
    await page.evaluate((path) => {
      const fetch = window.fetch
      window.fetch = async (...args) => {
        if (new URL(args[0], location.href).href !== path || args[1]?.method !== 'GET') return fetch(...args)
        window.fetch = fetch
        const reply = await fetch(...args)
        if (!reply.ok || reply.headers.has('x-rc-stub')) return reply
        const { targetId, epoch, thread, scope } = await reply.clone().json()
        window.draftRead = { targetId, epoch, scope, id: thread?.id, attached: thread?.attached }
        await new Promise((resolve) => (window.releaseRead = resolve))
        return reply
      }
    }, path)
  }
  async function heldRead() {
    await page.waitForFunction(() => typeof window.releaseRead === 'function')
    return page.evaluate(() => window.draftRead)
  }
  async function holdRestore() {
    await hold(prefs)
    await activate(restore)
    const real = await heldRead()
    if (!matched(real, same.epoch) || real.scope !== first.scope || !(await restore.isDisabled()))
      throw new Error('unexpected scoped read')
  }
  async function releaseRead() {
    await page.evaluate(async () => {
      window.releaseRead()
      delete window.releaseRead
      delete window.draftRead
      await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))
    })
  }
  await holdRestore()
  await select(1)
  await releaseRead()
  await restore.waitFor()
  check(
    'W15-105.selection',
    (await onlyText('')) && (await restore.isEnabled()),
    '旧选择的真实偏好回执暂缓交付，切换到第二会话后释放，未回填旧文字',
  )
  await select(0)
  await restore.waitFor()
  check(
    'W15-105.retained',
    (await onlyText('')) && (await restore.isEnabled()),
    '原选择的迟到结果未消费其暂存，返回时仍需手动恢复',
  )
  await holdRestore()
  await editor.fill(editing)
  await releaseRead()
  check(
    'W15-107.edit',
    (await onlyText(editing)) && !(await restore.count()),
    '同账号偏好读取期间明确输入新文字，释放真实响应后旧草稿不覆盖新编辑',
  )
  await editor.fill('')
  await restore.waitFor()
  check('W15-107.retry', (await onlyText('')) && (await restore.isEnabled()), '清空新编辑后可以重新申请恢复')
  const reading = settings()
  await activate(restore)
  const verified = await (await reading).json()
  await page.waitForFunction(
    (value) => document.querySelector('textarea[aria-label="会话消息输入"]')?.value === value,
    original,
  )
  check(
    'W15-104.restore',
    matched(verified, same.epoch) &&
      verified.scope === first.scope &&
      (await onlyText(original)) &&
      !(await restore.count()),
    '手动再次核对当前目标、代次和原生账号，仅恢复对应会话的文字，附件不恢复',
  )
  await editor.fill('')
  check(
    'W15-104.once',
    (await onlyText('')) && !(await restore.count()) && !writes.some((url) => url.endsWith('/messages')),
    '清空后不重复提供已消费的暂存，恢复未触发发送',
  )
  await editor.fill(original)
  await attach()
  check(
    'FE6.2.beforeChange',
    (await hasDraft()) && picks === 3,
    '第二次重连前当前会话三类草稿均存在，另一会话仍有暂存',
  )
  const changed = await reconnect(same.epoch, 'changed')
  await select(0)
  check(
    'W15-108.active',
    changed.epoch !== same.epoch &&
      changed.scope !== same.scope &&
      (await onlyText('')) &&
      !(await restore.count()),
    '同一目标原生账号改变，旧账号当前编辑与附件不可见，无手动恢复入口',
  )
  await select(1)
  check(
    'W15-108.saved',
    (await onlyText('')) && !(await restore.count()),
    '原生账号改变后另一会话的待恢复文字不可见',
  )
  const privateText = await page.evaluate(
    (values) => {
      const persisted = JSON.stringify([history.state, localStorage, sessionStorage])
      return values.every((value) => !persisted.includes(value))
    },
    [original, other, editing, text.buffer.toString(), png.toString('base64')],
  )
  check(
    'FE6.2.noReplay',
    privateText &&
      operations.size === 2 &&
      writes.filter((url) => url === base + '/disconnect' || url === base + '/reconnect').length === 4 &&
      !writes.some((url) => url.includes('/project-files?') || url.endsWith('/messages')),
    '当前页面历史、本地及会话存储中未找到合成草稿明文。仅两轮明确断开和重连，没有消息或工程写入',
  )
}
await pair(() => fixture(narrow, run, permit))
