// Every allowed mutation is scoped to one generated target and its revisions.
import assert from 'node:assert/strict'
import { button, field, fixture, pair, check } from './registry_fixture.mjs'
import { connections, hidden, list, once } from './ssh_detail.mjs'

let allow
function permit(req) {
  if (!allow || !allow(req)) return false
  allow = null
  return true
}
async function confirm(page, button, needle) {
  let expected = false
  page.once('dialog', async (prompt) => {
    expected = prompt.type() === 'confirm' && prompt.message().includes(needle)
    if (expected) await prompt.accept()
    else await prompt.dismiss()
  })
  await button.click()
  assert.ok(expected)
}
async function run(page, writes, activate) {
  const { who, targets, shortcut, detail, close } = await connections(page, activate)
  const [{ root, target, card, open, credentials }] = targets
  await activate(shortcut)
  const { live, keys } = await open()
  assert.ok(live.manuallyDisconnected && keys.savedPassword.revision)
  let revision = target.configRevision
  const matchingList = (predicate) =>
    page.waitForResponse(async (r) => {
      if (r.url() !== list || !r.ok()) return false
      const data = await r.json().catch(() => null)
      return data && predicate(data.items)
    })
  const input = field(detail, '连接显示名')
  async function rename(label, enter) {
    await activate(button(detail, '改名'))
    await input.fill('  ' + label + '  ')
    allow = (r) => {
      if (r.method() !== 'PATCH' || r.url() !== root) return false
      const body = r.postDataJSON()
      return body.label === label && body.expectedRevision === revision && Object.keys(body).length === 2
    }
    const [result, refresh] = await Promise.all([
      once(page, root, 'PATCH'),
      matchingList((items) =>
        items.some((row) => row.id === target.id && row.configRevision === revision + 1),
      ),
      enter ? input.press('Enter') : activate(button(detail, '保存名称')),
    ])
    const data = await result.json()
    const row = (await refresh.json()).items.find((t) => t.id === target.id)
    await hidden(input)
    await card.getByText(label, { exact: true }).first().waitFor()
    check(
      enter ? 'W06-123' : 'W06-122',
      result.ok() &&
        (await result.request().headerValue('x-rc-device')) === who.deviceId &&
        data.id === target.id &&
        data.label === label &&
        data.configRevision === revision + 1 &&
        row.label === label &&
        row.configRevision === revision + 1,
      (enter ? '回车' : '点击') + '保存名称，修订号递增，编辑态收起，独立清单与可见卡片更新',
    )
    revision = data.configRevision
  }
  await rename('first-label', false)
  await rename('second-label', true)
  const path = root + '/saved-password?revision=' + encodeURIComponent(keys.savedPassword.revision)
  const method = detail.getByLabel('SSH 认证方式')
  await detail.getByText('使用服务端已加密保存的密码，无需重新输入。').waitFor()
  allow = (r) => r.method() === 'DELETE' && r.url() === path
  const [removed, refresh] = await Promise.all([
    once(page, path, 'DELETE'),
    once(page, credentials),
    confirm(page, button(detail, '忘记密码'), '删除此连接保存的加密 SSH 密码'),
  ])
  await field(detail, 'SSH 密码').waitFor()
  check(
    'W06-119',
    removed.ok() &&
      (await removed.json()).accepted &&
      !(await refresh.json()).savedPassword &&
      (await method.inputValue()) === 'password' &&
      (await field(detail, 'SSH 密码').inputValue()) === '' &&
      !(await button(detail, '忘记密码').count()),
    '按已读版本确认删除保存密码，服务回读为空，表单恢复空白密码输入',
  )
  await close()
  const trigger = button(card, '连接')
  const reconnect = root + '/reconnect'
  allow = (r) =>
    r.method() === 'POST' &&
    r.url() === reconnect &&
    !!r.postDataJSON().operationId &&
    Object.keys(r.postDataJSON()).length === 1
  const [rejected] = await Promise.all([once(page, reconnect, 'POST'), activate(trigger)])
  const failure = await rejected.json()
  await field(detail, 'SSH 密码').waitFor()
  const visible = await detail.getByRole('alert').innerText()
  await close()
  check(
    'W06-027',
    rejected.status() === 409 &&
      failure.code === 'SAVED_SSH_CREDENTIALS_UNAVAILABLE' &&
      visible.includes(failure.detail) &&
      (await trigger.evaluate((el) => el === document.activeElement)),
    '服务明确拒绝无凭据重连，自动打开详情并保留提示，关闭后焦点回到连接按钮',
  )
  await open()
  allow = (r) => r.url() === root && r.method() === 'DELETE'
  const [final, read] = await Promise.all([
    once(page, root, 'DELETE'),
    matchingList((items) => items.length === 0),
    confirm(page, button(detail, '移除连接'), 'second-label'),
  ])
  await hidden(detail)
  await hidden(card)
  check(
    'W06-126',
    final.ok() && (await final.json()).accepted && !(await read.json()).items.length && writes.length === 6,
    '明确确认移除后详情与卡片消失，设备列表为空，未自动重连',
  )
}
await pair(() => fixture(false, run, permit))
