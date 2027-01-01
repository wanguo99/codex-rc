import { requireRegistry } from './fe11_registry_contract.mjs'
// Every link is issued inside this disposable registry. No share or copy action.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  button,
  field,
  origin,
  password,
  secret,
  login,
  fillNew,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { holdAccount } from './account_delay.mjs'
const named = api + 'admin/account-tickets'
const open = api + 'admin/open-invitations'
const consume = auth + 'account-tickets/consume'
const wait = (page, url, method = 'GET') =>
  page.waitForResponse((r) => r.url() === url && r.request().method() === method)
const hidden = (locator) => locator.waitFor({ state: 'detached' })
const nameOf = (page) => field(page, '用户名')
const valueOf = (page) => field(page, '一次性凭据')
const enter = (page) => field(page, '确认新密码').press('Enter')
const choose = (page) => button(page, '设置密码')
const blank = async (page) =>
  (await field(page, '新密码').inputValue()) === '' && (await field(page, '确认新密码').inputValue()) === ''
const permit = (request) =>
  request.method() === 'POST' && request.url() === consume && request.postDataJSON().purpose === 'invite'

async function prepare(page, record) {
  await page.goto(record.link)
  const token = valueOf(page)
  await token.waitFor()
  const user = nameOf(page)
  assert.ok(!new URL(page.url()).hash && (await token.inputValue()) === record.code)
  if (record.bound) {
    check(
      'W03-006',
      !(await user.isEditable()) && (await user.inputValue()) === record.name,
      '进入本次服务签发的定向邀请，清理片段，凭据与只读用户名相符',
    )
  } else {
    check(
      'W03-007',
      (await user.isEditable()) && (await user.inputValue()) === '',
      '进入本次服务签发的开放邀请，清理片段，领取者可自行填写用户名',
    )
    await user.fill(record.name)
  }
  const replacement = secret()
  await fillNew(page, replacement)
  return replacement
}
async function accept(record, kind) {
  await fixture(
    kind === 'tap',
    async (page, writes, activate) => {
      const replacement = await prepare(page, record)
      const send = () => (kind === 'enter' ? enter(page) : activate(choose(page)))
      if (kind === 'expire') {
        const status = await holdAccount(page, consume, 'POST', 15000, send)
        await page.getByRole('alert').filter({ hasText: '请求超时，结果待核对' }).waitFor()
        check(
          record.bound ? 'W03-153' : 'W03-154',
          status === 200 &&
            writes.length === 1 &&
            (await nameOf(page).inputValue()) === record.name &&
            (await valueOf(page).inputValue()) === record.code &&
            (await choose(page).isEnabled()) &&
            (await button(page, '返回登录').isEnabled()) &&
            (await blank(page)),
          '临时服务已受理，交付前触发 15 秒截止，保留用户名与凭据，解锁并清除两次密码，无重发',
        )
        if (process.env.RC_FE13_ACCOUNT_WALL_CLOCK === '1') {
          await activate(button(page, '返回登录'))
          await login(page, record.name, replacement, activate)
          check(
            record.bound ? 'W03-153.verified' : 'W03-154.verified',
            writes.filter((url) => url === consume).length === 1,
            '主动返回登录并用本次设置的密码核实账号，未重发邀请消费',
          )
        }
        return
      }
      const [reply] = await Promise.all([wait(page, consume, 'POST'), send()])
      await button(page, '登录').waitFor()
      const data = reply.request().postDataJSON()
      assert.ok(data.username === record.name && data.code === record.code && data.purpose === 'invite')
      const id = record.bound
        ? kind === 'enter'
          ? 'W03-055'
          : 'W03-053'
        : kind === 'enter'
          ? 'W03-056'
          : 'W03-054'
      check(
        id,
        reply.ok() && (await reply.json()).accepted && writes.length === 1 && writes[0] === consume,
        (kind === 'enter' ? '回车' : '触摸') + '按 invite 用途消费对应凭据一次，未自动登录',
      )
      check(
        'W03-011',
        (await page.locator('#login-name').inputValue()) === record.name &&
          (await page.getByText('密码已设置，请登录。', { exact: true }).isVisible()) &&
          !(await valueOf(page).count()),
        '使用已设置密码的用户名回到登录，移除一次性凭据并提示手动登录',
      )
    },
    permit,
  )
}
async function denied(record) {
  await fixture(
    false,
    async (page, writes) => {
      await prepare(page, record)
      await field(page, '确认新密码').fill(secret())
      await enter(page)
      await page.getByRole('alert').filter({ hasText: '两次新密码输入不一致' }).waitFor()
      assert.equal(writes.length, 0)
      await fillNew(page, secret())
      const [reply] = await Promise.all([wait(page, consume, 'POST'), enter(page)])
      await page.getByRole('alert').filter({ hasText: '一次性凭据无效或已过期' }).waitFor()
      check(
        'W03-059',
        reply.status() === 403 &&
          writes.length === 1 &&
          (await blank(page)) &&
          (await valueOf(page).inputValue()) === record.code,
        '两次新密码不同不提交，改正后已消费凭据被拒，立即清空密码与确认框',
      )
    },
    permit,
  )
}
async function late(old, next) {
  await fixture(
    false,
    async (page, writes) => {
      await prepare(page, old)
      const status = await holdAccount(
        page,
        consume,
        'POST',
        0,
        () => enter(page),
        async () => {
          await page.evaluate((hash) => {
            location.hash = hash
          }, new URL(next.link).hash)
          await page.locator('input[placeholder="请设置自己的用户名"]').waitFor()
          await nameOf(page).fill(next.name)
        },
        true,
      )
      check(
        'W03-155',
        status === 200 &&
          writes.length === 1 &&
          (await valueOf(page).inputValue()) === next.code &&
          (await nameOf(page).inputValue()) === next.name &&
          (await blank(page)) &&
          !(await page.getByRole('alert').count()) &&
          (await choose(page).isEnabled()),
        '旧提交已由服务受理，替换片段后旧表单信号中止，迟到应答不覆盖新开放邀请',
      )
    },
    permit,
  )
}
async function issue(page, writes, activate, actions, exerciseDelay) {
  await page.goto(origin)
  const admin = await login(page, 'admin', password, activate)
  const panel = page.getByRole('dialog', { name: '用户管理', exact: true })
  await activate(button(page, '用户管理'))
  await panel.getByRole('table').waitFor()
  await panel.getByRole('tab', { name: '创建用户', exact: true }).click()
  const control = panel.getByLabel('开户方式')
  if (!requireRegistry) {
    check(
      'FE3.invite.blocked',
      !admin.accountTickets && !(await control.count()) && !writes.includes(named) && !writes.includes(open),
      'Rust 不提供邀请签发能力，未提交邀请或兑换请求',
    )
    return
  }
  await control.selectOption('invite')
  const input = nameOf(panel)
  const result = field(panel, '单次注册链接')
  let sequence = 0
  async function create(bound) {
    const recipient = 'synthetic-recipient-' + ++sequence
    const endpoint = bound ? named : open
    const seconds = bound ? 900 : 300
    await panel.getByLabel('邀请有效时长').selectOption(String(seconds))
    await input.fill(bound ? recipient : '')
    // Named tickets are read before the open-invitation list. The panel stays
    // busy through that final read even if the named ticket is already visible.
    await panel.locator('.user-form button.primary:enabled').waitFor()
    const before = writes.length
    const [created, verified, directory] = await Promise.all([
      wait(page, endpoint, 'POST'),
      wait(page, auth + 'session'),
      wait(page, endpoint),
      input.press('Enter'),
    ])
    const ticket = await created.json()
    const who = await verified.json()
    const body = created.request().postDataJSON()
    const url = new URL(await result.inputValue())
    const hash = new URLSearchParams(url.hash.slice(1))
    assert.ok(
      url.origin === origin &&
        url.pathname === '/' &&
        !url.search &&
        hash.get('account') === 'invite' &&
        hash.get('code') === ticket.code,
    )
    assert.equal(hash.get('username'), bound ? recipient : null)
    assert.deepEqual(
      body,
      bound
        ? { purpose: 'invite', username: recipient, expiresInSeconds: seconds }
        : { expiresInSeconds: seconds },
    )
    check(
      bound ? 'W04-082' : 'W04-083',
      created.status() === 201 &&
        writes.length === before + 1 &&
        writes.at(-1) === endpoint &&
        (await directory.json()).items.some((t) => t.id === ticket.id),
      '用户名栏按 Enter，按绑定状态选择本次签发接口与有效时长，重新读取票据目录',
    )
    check(
      'W04-084',
      who.authenticated &&
        who.user.id === admin.user.id &&
        who.deviceId === admin.deviceId &&
        who.workspace.id === admin.workspace.id,
      '仍为同一管理员、设备与工作区，H027 复核通过，链接与实际票据相符',
    )
    // The refreshed directory may still move the form after the POST.
    await hidden(panel.getByRole('status').filter({ hasText: '正在读取' }))
    await button(panel, '隐藏').press('Enter')
    await hidden(result)
    return { bound, name: recipient, link: url.href, code: ticket.code }
  }
  for (const bound of [true, false]) {
    for (const kind of actions) {
      const ticket = await create(bound)
      await accept(ticket, kind)
      if (bound && kind === 'tap') await denied(ticket)
    }
  }
  if (exerciseDelay) await late(await create(true), await create(false))
}
function run(actions, exerciseDelay) {
  return pair(() =>
    fixture(
      false,
      (page, writes, activate) => issue(page, writes, activate, actions, exerciseDelay),
      (r) => requireRegistry && r.method() === 'POST' && [named, open].includes(r.url()),
    ),
  )
}
export const delivery = () => run(['tap', 'enter'], false)
export const full = () => run(['tap', 'enter', 'expire'], true)
if (process.argv[1] === import.meta.filename) await full()
