// Only allow the entered synthetic title and the one explicitly selected archive row.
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
import { sessionFilter } from '../../frontend/tests/session-filter.mjs'
const old = 'alpha history',
  next = 'renamed sample',
  archived = 'alpha archived'
let device, epoch, base, rename, restore, entryPath
const params = (r) => new URL(r.url()).searchParams
function permit(q) {
  if (!base || q.headers()['x-rc-device'] !== device) return false
  if (q.method() === 'PATCH')
    return (
      q.url().startsWith(entryPath + 'reading?') &&
      params(q).get('epoch') === epoch &&
      params(q).get('archived') === 'false'
    )
  if (q.method() !== 'POST' || ![rename, restore].includes(q.url())) return false
  const data = q.postDataJSON()
  return (
    data.connectionEpoch === epoch &&
    !!data.operationId &&
    (q.url() === restore || (data.archived === false && data.name === next))
  )
}
async function run(page, writes, activate, requireCurrent = false) {
  const rust = mode === 'rust' && !requireCurrent
  const row = (title) => page.locator('.thread-entry').filter({ has: page.getByText(title, { exact: true }) })
  const heading = (title) => page.locator('.chat').getByRole('heading', { name: title, exact: true })
  const dialog = (name) => page.getByRole('dialog', { name, exact: true })
  const menu = dialog('会话管理'),
    actions = menu.getByRole('region', { name: '全部操作', exact: true })
  const filter = sessionFilter(page, 'status')
  const replies = []
  page.on('response', (r) => replies.push(r))
  const targets = api + 'targets'
  const start = page.waitForResponse(targets),
    live = page.waitForResponse((r) => r.url().endsWith('/active-threads'))
  await page.goto(origin)
  device = (await login(page, 'admin', password, activate)).deviceId
  const target = (await (await start).json()).items[0]
  base = targets + '/' + encodeURIComponent(target.id)
  epoch = (await (await live).json()).epoch
  const id = await row(old).getAttribute('data-thread-id')
  const path = (key) => base + '/threads/' + encodeURIComponent(key) + '/'
  entryPath = path(id)
  rename = entryPath + 'rename'
  const sent = () => writes.filter((url) => url === rename || url === restore).length
  async function open(title, label) {
    await activate(row(title).locator('.thread-row'))
    await heading(title).waitFor()
    await activate(button(page, '当前会话更多操作'))
    await button(actions, '置顶会话').waitFor()
    const more = button(actions, '展开全部操作')
    if (await more.isVisible()) await activate(more)
    await activate(button(actions, label))
  }
  const read = page.locator('.chat').getByText('rename snapshot', { exact: true })
  await open(old, '重命名')
  const form = dialog('重命名会话')
  const name = form.getByLabel('新名称')
  await name.waitFor()
  await read.waitFor()
  const ok = button(form, '重命名会话')
  const keys = new Set()
  async function submit() {
    await name.fill('  ' + next + '  ')
    const before = replies.length
    const wait = page.waitForResponse(rename)
    if (narrow) await activate(ok)
    else await name.press('Enter')
    const response = await wait
    const result = await response.json()
    const q = response.request(),
      data = q.postDataJSON()
    const checks = replies.slice(before)
    const valid =
      permit(q) &&
      !keys.has(data.operationId) &&
      checks.some((r) => r.url() === targets && r.ok()) &&
      checks.some((r) => r.url() === base + '/pending' && r.ok())
    keys.add(data.operationId)
    return { response, result, data, valid }
  }
  const confirmed = await submit()
  if (rust) {
    const { response, result, data, valid } = confirmed
    const error = form.getByRole('alert')
    await error.waitFor()
    check(
      narrow ? 'W10-217.refused' : 'W10-083.refused',
      valid &&
        response.status() === 422 &&
        response.headers()['x-rc-stub'] === 'true' &&
        result.code === 'NOT_IMPLEMENTED' &&
        result.phase === 'before_dispatch' &&
        data.name === next &&
        (await heading(old).isVisible()) &&
        sent() === 1 &&
        (await error.innerText()).includes('未执行') &&
        (await name.inputValue()) === '  ' + next + '  ' &&
        (await ok.isEnabled()) &&
        !(await row(next).count()) &&
        (await read.isVisible()),
      '原窗口按键或轻点仅发送同会话、独立编号和去空格后的名称，Rust 拒绝后保留原标题、输入和正文',
    )
    await activate(button(form, '取消'))
    await activate(button(menu, '关闭会话管理'))
    if (narrow) await activate(button(page, '返回会话列表'))
    const unavailable = page.waitForResponse(
      (r) => r.url().startsWith(base + '/threads?') && params(r).get('archived') === 'true',
    )
    await filter.selectOption('archived')
    const refused = await unavailable
    const failure = await refused.json()
    await page.locator('.thread-list').getByText('alpha · 会话暂不可用', { exact: true }).waitFor()
    check(
      'FE4.manage.archive.blocked',
      refused.status() === 422 &&
        failure.code === 'NOT_IMPLEMENTED' &&
        failure.phase === 'before_dispatch' &&
        !(await row(archived).count()) &&
        sent() === 1,
      'Rust H080 拒绝归档目录，无法进入归档搜索和恢复动作，未借用普通行',
    )
    return
  }
  await form.waitFor({ state: 'detached' })
  await heading(next).waitFor()
  check(
    narrow ? 'W10-217' : 'W10-083',
    confirmed.valid &&
      confirmed.response.ok() &&
      confirmed.result.threadId === id &&
      confirmed.result.state === 'confirmed' &&
      confirmed.result.operationId === confirmed.data.operationId &&
      confirmed.data.name === next &&
      sent() === 1 &&
      (await read.isVisible()) &&
      !(await heading(old).count()),
    narrow
      ? '手机菜单轻点使用独立操作号，去空格后提交原会话，确认后标题刷新，正文保留'
      : '输入框 Enter 使用独立操作号，去空格后仅提交一次，原会话标题刷新，阅读保持',
  )
  if (narrow) await activate(button(page, '返回会话列表'))
  await row(next).waitFor()
  await filter.selectOption('archived')
  await row(archived).waitFor()
  const aid = await row(archived).getAttribute('data-thread-id')
  restore = path(aid) + 'unarchive'
  const input = page.getByRole('textbox', { name: '搜索会话', exact: true })
  if (!narrow) await activate(button(page, '搜索会话'))
  const searched = page.waitForResponse(
    (r) => r.url().startsWith(base + '/threads?') && params(r).get('search') === 'archived',
  )
  await input.fill('archived')
  const found = await searched
  await row(archived).waitFor()
  const catalog = page.waitForResponse((r) => r.url().startsWith(base + '/models?'))
  await activate(button(page, '新建会话'))
  const reply = await catalog
  const model = await reply.json()
  const create = dialog('新建会话')
  const choice = create.getByLabel('初始模型', { exact: true })
  await choice.waitFor()
  check(
    narrow ? 'W10-243' : 'W10-242',
    found.ok() &&
      params(found).get('archived') === 'true' &&
      reply.ok() &&
      params(reply).get('epoch') === epoch &&
      reply.request().headers()['x-rc-device'] === device &&
      model.available &&
      model.items[0].model === 'synthetic' &&
      (await choice.locator('option').allTextContents()).includes('Fixture choice') &&
      (await create.getByLabel('新建会话连接').inputValue()) === target.id &&
      (await button(create, '创建会话').isDisabled()) &&
      sent() === 1,
    '从归档搜索进入新建，按原目标和代次读取真实模型，显示可选项，无目录不允许创建',
  )
  await activate(button(create, '关闭新建会话'))
  await create.waitFor({ state: 'detached' })
  await row(archived).waitFor()
  if ((await input.isVisible()) && (await input.inputValue()))
    await activate(page.getByTitle('清空搜索', { exact: true }))
  await open(archived, '恢复归档')
  const confirmation = dialog('恢复归档')
  const resultWait = page.waitForResponse(restore)
  await activate(button(confirmation, '恢复归档'))
  const returned = await resultWait
  const receipt = await returned.json(),
    q = returned.request(),
    request = q.postDataJSON()
  await confirmation.waitFor({ state: 'detached' })
  await heading(archived).waitFor({ state: 'detached' })
  await row(archived).waitFor({ state: 'detached' })
  await filter.selectOption('all')
  await row(archived).waitFor()
  check(
    narrow ? 'W10-218' : 'W10-086',
    permit(q) &&
      !keys.has(request.operationId) &&
      returned.ok() &&
      receipt.operationId === request.operationId &&
      receipt.action === 'unarchive' &&
      receipt.state === 'confirmed' &&
      receipt.threadId === aid &&
      (await row(archived).getAttribute('data-thread-id')) === aid &&
      sent() === 2,
    '从菜单确认恢复归档，原会话号与独立操作号匹配，退出旧阅读，普通历史重现，不启动任务',
  )
}
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
export { run, permit }
