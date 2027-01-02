// Registration can reach only these two fresh, explicitly pinned loopback
// fixtures. Selecting a creation dialog never submits a new native session.
import assert from 'node:assert/strict'
import {
  api,
  button,
  field,
  fixture,
  login,
  origin,
  pair,
  password,
  check,
  syntheticSSH,
} from './registry_fixture.mjs'
const policy = api + 'enrollment-policy'
const approvals = api + 'approved-bindings'
const pending = api + 'environment-requests'
const list = api + 'targets'
const enroll = api + 'enroll-ssh'
const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })
const hidden = (el) => el.waitFor({ state: 'detached' })
const once = (page, url) => page.waitForResponse((r) => r.url() === url && r.request().method() === 'GET')
const operations = new Set()
assert.equal(syntheticSSH.length, 2)
async function exercise(touch) {
  const target = syntheticSSH[Number(touch)]
  assert.ok(target.address === '127.0.0.1' && target.port > 1024 && target.password && target.user)
  let sent = false
  function permit(req) {
    if (req.url() !== enroll || req.method() !== 'POST' || sent) return false
    const body = req.postDataJSON()
    const proof = body.credential
    if (
      body.label !== target.label ||
      body.address !== target.address ||
      body.port !== target.port ||
      body.linuxUser !== target.user ||
      proof?.method !== 'password' ||
      proof.password !== target.password ||
      proof.remember !== false ||
      !proof.operationId ||
      operations.has(proof.operationId)
    )
      return false
    operations.add(proof.operationId)
    sent = true
    return true
  }
  await fixture(
    touch,
    async (page, writes, activate) => {
      const calls = []
      page.on('request', (r) => {
        if ([approvals, pending, policy, list, enroll].includes(r.url())) calls.push(r.url())
      })
      await page.goto(origin)
      const initial = once(page, list)
      const who = await login(page, 'admin', password, activate)
      assert.equal((await (await initial).json()).items.length, Number(touch))
      const panel = dialog(page, '连接管理')
      const form = dialog(page, '新增 SSH 连接')
      async function manage() {
        if (touch) await activate(button(page, '展开导航侧栏'))
        await activate(button(page, '连接管理'))
      }
      const start = calls.length
      const [bindings, requests, options] = await Promise.all([
        once(page, approvals),
        once(page, pending),
        once(page, policy),
        touch ? manage() : activate(button(page, '添加 Codex 设备')),
      ])
      const settings = await options.json()
      assert.ok(
        settings.directOnly &&
          settings.selfService &&
          !settings.firstUseAvailable &&
          !settings.windowsAvailable,
      )
      for (const result of [bindings, requests, options]) {
        assert.ok(result.ok() && (await result.request().headerValue('x-rc-device')) === who.deviceId)
      }
      const partial = (await requests.headerValue('x-rc-stub')) === 'true'
      if (touch) await activate(button(panel, '添加 Codex 设备'))
      await form.waitFor()
      const reads = calls.slice(start).filter((url) => url !== list)
      check(
        'W05-003',
        reads.length === 3 && [approvals, pending, policy].every((url) => reads.includes(url)) && !sent,
        partial
          ? '当前设备读取登记能力、绑定和申请，Rust 申请列表占位，不能视为空申请'
          : '当前设备读取登记能力、绑定和本人申请，无登记写入',
      )
      if (!touch)
        check(
          'W05-001',
          (await panel.count()) === 1 && (await form.isVisible()),
          '空列表直接进入连接管理，策略就绪后自动打开新增连接',
        )
      check(
        'W05-005',
        !(await button(panel, '添加已核准连接').count()) &&
          (!partial || (await panel.getByText('当前服务暂不支持读取登记申请。').count()) === 1),
        '仅直接连接策略不提供核准认领，申请读取受限时明确告知',
      )
      await field(form, '主机 IP').fill(target.address)
      await field(form, 'SSH 用户名').fill(target.user)
      await activate(form.locator('summary'))
      await form.getByLabel('SSH 端口').fill(String(target.port))
      await form.getByLabel('连接名称').fill(target.label)
      const credential = field(form, 'SSH 密码')
      await credential.fill(target.password)
      const [registered] = await Promise.all([
        page.waitForResponse(enroll),
        touch ? credential.press('Enter') : activate(button(form, '验证并连接')),
      ])
      const data = await registered.json()
      await hidden(form)
      const hint = panel.locator('.enrollment-notice')
      await hint.getByText('设备已就绪。').waitFor()
      assert.ok(
        data.targetId &&
          data.connectionEpoch &&
          data.binding.hostFingerprint === target.fingerprint &&
          data.binding.targetId === data.targetId,
      )
      check(
        touch ? 'W05-046' : 'W05-044',
        sent &&
          registered.status() === 201 &&
          data.state === 'online' &&
          (await registered.request().headerValue('x-rc-device')) === who.deviceId &&
          writes.filter((url) => url === enroll).length === 1,
        (touch ? '从密码栏回车' : '点击验证并连接') +
          '只向已固定的隔离 Linux 端点发起一次验证，口令不记住，独立操作号与设备绑定有效',
      )
      const creation = dialog(page, '新建会话')
      const row = page.locator('.thread-row').filter({ hasText: target.label + ' current' })
      const choose = touch ? '继续已有会话' : '新建会话'
      // The registration notice can appear before the directory finishes refreshing.
      await page.waitForFunction(
        () => document.querySelector('button[aria-label="刷新连接列表"]')?.disabled === false,
      )
      await activate(button(hint, choose))
      await hidden(panel)
      if (touch) {
        await row.waitFor()
        check(
          'W05-053',
          !(await creation.count()) &&
            !(await page.locator('.thread-row').filter({ hasText: 'alpha current' }).count()),
          '继续已有会话定位到新目标，旧目标隐藏，不触发会话创建',
        )
      } else {
        await creation.waitFor()
        await page.waitForFunction(
          (id) => document.querySelector('select[aria-label="新建会话连接"]')?.value === id,
          data.targetId,
        )
        check(
          'W05-052',
          (await field(creation, '新建会话连接').inputValue()) === data.targetId && writes.length === 2,
          '关闭连接管理并打开新建面板，定位已核验目标，未提交创建请求',
        )
        await activate(button(creation, '关闭新建会话'))
        await hidden(creation)
      }
      await manage()
      const card = panel.locator('.environment-card').filter({ hasText: target.label })
      await activate(button(card, '查看会话'))
      await hidden(panel)
      await row.waitFor()
      check(
        touch ? 'W06-133' : 'W06-022',
        (await row.count()) === 1 && writes.length === 2,
        '从在线卡片回到当前目标的会话列表，除登录和显式登记外无其他写入',
      )
    },
    permit,
  )
}
await pair(async () => {
  await exercise(false)
  await exercise(true)
})
