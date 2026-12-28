import { requireRegistry } from './fe11_registry_contract.mjs'
// Fresh administrator and member on distinct devices of the same temporary server.
import {
  api,
  auth,
  password,
  origin,
  button,
  field,
  secret,
  login,
  fillNew,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'

const users = api + 'admin/users'
const tickets = api + 'admin/account-tickets'
const invitations = api + 'admin/open-invitations'
const name = 'registry-member'
let subject
let ticket
function permit(req) {
  const url = req.url()
  switch (req.method()) {
    case 'POST':
      return url === users || ([tickets, invitations].includes(url) && requireRegistry)
    case 'PATCH':
      return !!subject && [subject, subject + '/role'].includes(url)
    case 'DELETE':
      return !!ticket && url === ticket
    default:
      return false
  }
}
const tab = (panel, name) => panel.getByRole('tab', { name, exact: true })
const list = '用户列表'
const create = '创建用户'
const wait = (page, url, method = 'GET') =>
  page.waitForResponse((r) => r.url() === url && r.request().method() === method)
async function confirm(page, select, value, accept) {
  let prompt = ''
  page.once('dialog', async (dialog) => {
    prompt = dialog.message()
    if (accept) await dialog.accept()
    else await dialog.dismiss()
  })
  await select.selectOption(value)
  return prompt
}

async function run(page, writes, activate) {
  const initial = secret()
  await page.goto(origin)
  const admin = await login(page, 'admin', password, activate)
  const panel = page.getByRole('dialog', { name: '用户管理', exact: true })
  const open = button(page, '用户管理')
  const directory = wait(page, users)
  const order = []
  let sessions = 0
  page.on('request', (r) => {
    if (r.method() === 'GET' && [users, tickets, api + 'admin/open-invitations'].includes(r.url()))
      order.push(r.url())
    if (r.url() === auth + 'session') sessions++
  })
  await open.click()
  await panel.getByRole('table').waitFor()
  check(
    'W04-001',
    (await directory).ok() && (await tab(panel, list).getAttribute('aria-selected')) === 'true',
    '侧栏打开用户管理，第一项为用户列表，成功读取名单',
  )
  check(
    'W04-117',
    order.join() === (requireRegistry ? [users, tickets, api + 'admin/open-invitations'] : [users]).join(),
    '按服务能力顺序读取名单与票据，不读取未开放票据',
  )
  check(
    'W04-028',
    (await field(panel, 'admin 的权限').isDisabled()) &&
      (await field(panel, 'admin 的操作').locator('option[value="toggle"]').isDisabled()),
    '唯一可用管理员不能通过面板降权或禁用自己',
  )
  await tab(panel, create).click()
  await field(panel, '用户名').fill(name)
  await field(panel, '初始密码').fill(initial)
  if (!requireRegistry)
    check(
      'FE3.admin.capability',
      !admin.accountTickets && !(await panel.getByLabel('开户方式').count()),
      '服务未开放票据时只按实际能力提供指定密码开户',
    )
  const createResult = wait(page, users, 'POST')
  await button(panel, create).click()
  const created = await createResult
  const user = await created.json()
  await tab(panel, list).click()
  const role = field(panel, name + ' 的权限')
  const action = field(panel, name + ' 的操作')
  const row = panel.getByRole('row').filter({ hasText: name })
  await row.getByText(/下次登录须改密/).waitFor()
  check(
    'W04-071',
    created.status() === 201 &&
      user.username === name &&
      !!user.id &&
      user.id !== admin.user.id &&
      user.platformRole === 'user' &&
      user.mustChangePassword &&
      writes.filter((p) => p === users).length === 1,
    '创建一个强制改密的普通账号，回读姓名和初始状态',
  )
  subject = users + '/' + encodeURIComponent(user.id)
  check(
    'W04-109',
    (await role.isDisabled()) && (await action.isEnabled()),
    '未改初始密码的普通账号禁止提权，保留操作菜单',
  )
  const updated = secret()
  await fixture(false, async (other, requests, click) => {
    await other.goto(origin)
    const member = await login(other, name, initial, click)
    const current = field(other, '当前密码')
    await current.fill(initial)
    check(
      'W03-089',
      member.mustChangePassword &&
        !(await other.locator('.workspace').count()) &&
        (await current.getAttribute('autocomplete')) === 'current-password' &&
        (await current.getAttribute('type')) === 'password' &&
        (await current.inputValue()) === initial,
      '改密前工作台不可见，当前密码使用密码栏并保留浏览器补全标识',
    )
    await fillNew(other, updated)
    const response = wait(other, auth + 'password', 'POST')
    await button(other, '修改密码').click()
    await other.locator('.workspace').waitFor()
    check(
      'W03-092',
      (await response).ok() && requests.filter((p) => p === auth + 'password').length === 1,
      '初次改密一次，重新核验后才进入工作台',
    )
    check(
      'W04-004',
      !(await button(other, '用户管理').count()) && member.workspace.id !== admin.workspace.id,
      '普通用户无管理入口，与管理员工作区隔离',
    )
    await button(panel, '关闭管理面板').click()
    await open.click()
    await role.waitFor()
    check(
      'W04-020',
      (await role.isEnabled()) && (await role.inputValue()) === 'user',
      '重新读取成功改密后的用户，启用角色选择',
    )
    const attempts = writes.length
    const text = await confirm(page, action, 'toggle', false)
    check(
      'W04-033',
      text.includes('禁用') && attempts === writes.length && (await action.inputValue()) === '',
      '取消禁用不写，操作菜单复位',
    )
    const disabled = wait(page, subject, 'PATCH')
    await confirm(page, action, 'toggle', true)
    const off = await disabled
    await row.getByText('已禁用', { exact: true }).waitFor()
    check(
      'W04-031',
      off.ok() &&
        off.request().postDataJSON().enabled === false &&
        (await off.json()).enabled === false &&
        writes.length === attempts + 1,
      '仅对所选普通账号写入禁用，服务器确认并刷新',
    )
    await other.reload()
    await button(other, '登录').waitFor()
    check(
      'W04-031.revoked',
      !(await other.locator('.workspace').count()),
      '禁用撤销另一个设备的登录，刷新不能再访问工作台',
    )
    const enable = await confirm(page, action, 'toggle', false)
    check(
      'W04-034',
      enable.includes('启用') && writes.length === attempts + 1 && (await role.isDisabled()),
      '取消启用保留禁用状态',
    )
    const enabled = wait(page, subject, 'PATCH')
    await confirm(page, action, 'toggle', true)
    const on = await enabled
    await row.getByText('已启用', { exact: true }).waitFor()
    check(
      'W04-032',
      on.ok() &&
        on.request().postDataJSON().enabled === true &&
        (await on.json()).enabled === true &&
        writes.length === attempts + 2,
      '所选普通账号重新启用，读取启用状态',
    )
    const active = await login(other, name, updated, click)
    check(
      'W04-032.readback',
      active.user.id === user.id && !active.mustChangePassword,
      '重新启用后本人可用自己设置的密码登录',
    )
  })
  const before = writes.length
  const question = await confirm(page, role, 'admin', false)
  check(
    'W04-024',
    question.includes('平台管理员') && writes.length === before && (await role.inputValue()) === 'user',
    '取消提权保留服务端已确认角色，不发送请求',
  )
  const promote = wait(page, subject + '/role', 'PATCH')
  await confirm(page, role, 'admin', true)
  const change = await promote
  if (!requireRegistry) {
    await panel.getByRole('alert').waitFor()
    check(
      'W04-026',
      change.status() === 422 && (await role.inputValue()) === 'user' && writes.length === before + 1,
      'Rust 明确拒绝角色变更，保留普通用户并提示，未重试',
    )
    await button(panel, '关闭管理面板').click()
    await open.click()
    await role.waitFor()
    check(
      'W04-026.readback',
      (await role.inputValue()) === 'user' && writes.length === before + 1,
      '重新打开确认角色未改变',
    )
    return
  }
  await role.locator('option[value="admin"]:checked').waitFor({ state: 'attached' })
  check(
    'W04-022',
    change.ok() &&
      (await change.json()).platformRole === 'admin' &&
      (await role.inputValue()) === 'admin' &&
      writes.length === before + 1,
    '经确认提升目标账号权限一次，列表读回新角色',
  )
  const demote = wait(page, subject + '/role', 'PATCH')
  await confirm(page, role, 'user', true)
  const lower = await demote
  await role.locator('option[value="user"]:checked').waitFor({ state: 'attached' })
  check(
    'W04-023',
    lower.ok() && (await lower.json()).platformRole === 'user' && writes.length === before + 2,
    '经确认降为普通用户，读回原角色',
  )
  await tab(panel, create).click()
  await panel.getByLabel('开户方式').selectOption('invite')
  await field(panel, '用户名').fill('registry-invited')
  const seen = sessions
  const sent = wait(page, tickets, 'POST')
  const refreshed = wait(page, tickets)
  await button(panel, '创建邀请').click()
  const createdTicket = await sent
  const issued = await createdTicket.json()
  const link = field(panel, '单次注册链接')
  const url = new URL(await link.inputValue())
  const params = new URLSearchParams(url.hash.slice(1))
  check(
    'W04-080',
    createdTicket.status() === 201 &&
      url.origin === origin &&
      !url.search &&
      params.get('username') === issued.username &&
      params.get('code') === issued.code &&
      !!issued.id,
    '定向邀请仅在同源链接片段显示本次签发内容',
  )
  check('W04-084', sessions === seen + 1, '显示前触发一次管理员会话敏感复核')
  ticket = tickets + '/' + encodeURIComponent(issued.id)
  await button(panel, '隐藏').click()
  await link.waitFor({ state: 'detached' })
  const active = (await (await refreshed).json()).items
  await panel.locator('.ticket-row').filter({ hasText: issued.username }).waitFor()
  check(
    'W04-093',
    active.length === 1 &&
      active[0].id === issued.id &&
      !active[0].code &&
      (await panel.locator('.ticket-row').count()) === 1 &&
      !writes.includes(ticket),
    '隐藏只清明文，仍保留待用凭据',
  )
  await field(panel, '用户名').fill('')
  await panel.getByLabel('邀请有效时长').selectOption('300')
  const offer = wait(page, invitations, 'POST')
  const reread = wait(page, invitations)
  await button(panel, '创建邀请').click()
  const accepted = await offer
  const input = accepted.request().postDataJSON()
  const free = await accepted.json()
  const shared = new URL(await link.inputValue())
  const fragment = new URLSearchParams(shared.hash.slice(1))
  check(
    'W04-081',
    accepted.status() === 201 &&
      Object.keys(input).join() === 'expiresInSeconds' &&
      input.expiresInSeconds === 300 &&
      shared.origin === origin &&
      !shared.search &&
      !fragment.has('username') &&
      fragment.get('account') === 'invite' &&
      fragment.get('code') === free.code &&
      !!free.id &&
      free.id !== issued.id &&
      writes.filter((p) => p === invitations).length === 1,
    '开放邀请只发送五分钟有效期，同源注册链接片段不含用户名',
  )
  const unclaimed = (await (await reread).json()).items
  const rows = panel.locator('.ticket-row')
  const named = rows.filter({ hasText: issued.username })
  const unnamed = rows.filter({ hasText: '由受邀者设置用户名' })
  await unnamed.waitFor()
  const contents = await rows.allInnerTexts()
  check(
    'W04-098',
    unclaimed.length === 1 &&
      unclaimed[0].id === free.id &&
      !unclaimed[0].code &&
      free.expiresAt < issued.expiresAt &&
      contents.length === 2 &&
      contents[0].includes('由受邀者设置用户名') &&
      contents[1].includes(issued.username) &&
      contents.every(
        (text) => text.includes('有效至') && !text.includes(free.code) && !text.includes(issued.code),
      ),
    '晚创建的短期开放邀请排在长期定向邀请之前，列表不包含明文',
  )
  await button(panel, '隐藏').click()
  await link.waitFor({ state: 'detached' })
  const withdraw = async (target, path, id, count, purpose) => {
    ticket = tickets + '/' + encodeURIComponent(id)
    const removed = wait(page, ticket, 'DELETE')
    const refreshed = wait(page, path)
    await button(target, '撤销凭据').click()
    const current = (await (await refreshed).json()).items
    await target.waitFor({ state: 'detached' })
    check(
      purpose,
      (await removed).ok() &&
        writes.filter((p) => p === ticket).length === 1 &&
        !current.length &&
        (await rows.count()) === count &&
        !(await link.count()),
      '按本条邀请编号撤销一次，回读对应目录为空，其余行数与预期一致',
    )
  }
  await withdraw(named, tickets, issued.id, 1, 'W04-100')
  await withdraw(unnamed, invitations, free.id, 0, 'W04-101')
}

await pair(() => fixture(false, run, permit))
