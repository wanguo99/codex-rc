// Dedicated keys remain inside the real disposable service. Only public
// values are compared in memory. Rust must reject both initial requests.
import assert from 'node:assert/strict'
import { button, field, fixture, pair, mode, check } from './registry_fixture.mjs'
import { connections, once } from './ssh_detail.mjs'

let allow
const operations = new Set()
function permit(req) {
  if (!allow || !allow(req)) return false
  allow = null
  return true
}

async function run(page, writes, activate) {
  const { targets, shortcut, detail, close } = await connections(page, activate)
  await activate(shortcut)
  const method = detail.getByLabel('SSH 认证方式')
  const submit = button(detail, '验证并连接')
  const rotate = button(detail, '更换专用密钥')
  const publicInput = field(detail, 'Ed25519 公钥')
  const active = field(detail, '在目标 Linux 用户中授权此公钥')
  const candidate = field(detail, '授权新公钥后验证并替换')

  for (const item of targets) {
    const { host, root, card, open, disconnect, credentials } = item
    const catalog = host.label === 'catalog'
    const { keys, live } = await open()
    assert.ok(live.manuallyDisconnected && !keys.active && !keys.savedPassword)
    await method.selectOption('dedicated')
    if (catalog) {
      await activate(button(detail, '登记已有公钥'))
      await publicInput.fill(host.publicKey)
    }

    async function write(url, verb, action, valid, refresh = true) {
      allow = (r) => r.url() === url && r.method() === verb && valid(r.postDataJSON())
      const [res, read] = await Promise.all([
        once(page, url, verb),
        refresh ? once(page, credentials) : null,
        action(),
      ])
      return { res, data: await res.json(), after: read && (await read.json()) }
    }
    const { res, data, after } = await write(
      credentials,
      'POST',
      () => activate(button(detail, catalog ? '保存公钥信息' : '生成专用公钥')),
      (body) =>
        catalog
          ? body.method === 'public_only' &&
            body.publicKey === host.publicKey &&
            Object.keys(body).length === 2
          : !Object.keys(body).length,
    )
    if (mode === 'rust') {
      await detail.getByText('当前服务暂不支持此操作。', { exact: true }).waitFor()
      check(
        catalog ? 'W06-110' : 'W06-107',
        res.status() === 422 &&
          data.code === 'NOT_IMPLEMENTED' &&
          (await res.headerValue('x-rc-stub')) === 'true' &&
          !after.active &&
          !after.candidate &&
          (await submit.isDisabled()) &&
          !(await rotate.count()),
        'Rust 拒绝' +
          (catalog ? '登记已有公钥' : '生成专用公钥') +
          '，凭据读回无生效或候选项，不能发起认证或轮换',
      )
      await close()
      continue
    }
    assert.ok(
      res.status() === 201 &&
        data.revision === 1 &&
        !after.candidate &&
        after.active.publicKey === data.publicKey &&
        !JSON.stringify(data).includes('PRIVATE KEY'),
    )
    if (catalog) {
      await detail.getByText(/此公钥仅登记身份/).waitFor()
      check(
        'W06-110',
        data.kind === 'public_only' &&
          !data.hasPrivateKey &&
          data.publicKey.trim() === host.publicKey &&
          (await field(detail, '已登记的公钥').inputValue()) === data.publicKey &&
          (await submit.isDisabled()),
        '只登记临时端点的公钥，页面明确仅标识，不允许托管私钥认证',
      )
      await close()
      continue
    }
    check(
      'W06-107',
      data.kind === 'dedicated' &&
        data.hasPrivateKey &&
        after.active.fingerprint === data.fingerprint &&
        (await active.inputValue()) === data.publicKey &&
        (await active.evaluate((e) => e.readOnly)),
      '服务生成独立凭据，界面仅以只读字段展示同一公钥，复读指纹一致',
    )

    async function authenticate(step, proof) {
      const next = !!proof
      const key = proof ?? data
      const keyboard = step === 'W06-106'
      const perform = () =>
        next ? activate(button(detail, '验证新密钥')) : keyboard ? submit.press('Enter') : activate(submit)
      const {
        res,
        data: reply,
        after: read,
      } = await write(root + '/connect', 'POST', perform, (body) => {
        if (!body.operationId || operations.has(body.operationId) || body.revision !== key.revision)
          return false
        operations.add(body.operationId)
        return next
          ? body.method === 'candidate' && body.candidateId === key.id && Object.keys(body).length === 4
          : body.method === 'dedicated' && Object.keys(body).length === 3
      })
      await card.locator('.device-state[data-state="online"]').waitFor()
      await detail.locator('.connection-detail-state[data-state="online"]').waitFor()
      check(
        step,
        res.ok() &&
          reply.targetId === item.target.id &&
          operations.has(reply.operationId) &&
          !read.candidate &&
          read.active?.fingerprint === key.fingerprint &&
          read.active.revision === key.revision,
        (next ? '携带候选编号验证新密钥' : keyboard ? '回车激活专用密钥' : '点击使用专用密钥') +
          '，核对修订和独立操作号，认证后生效公钥与预期一致',
      )
      await close()
      await page
        .locator('.thread-row')
        .filter({ hasText: host.label + ' current' })
        .waitFor({ state: 'attached' })
      if (next) return
      allow = (r) =>
        r.url() === root + '/disconnect' && r.method() === 'POST' && !!r.postDataJSON().connectionEpoch
      await disconnect()
      // Disconnect changes sort order. Wait for the refreshed cards to settle.
      await page.waitForFunction(
        () => document.querySelector('button[aria-label="刷新连接列表"]')?.disabled === false,
      )
      const fresh = await open()
      await active.waitFor()
      check(
        'W06-087',
        !fresh.keys.savedPassword &&
          fresh.keys.active?.hasPrivateKey &&
          (await method.inputValue()) === 'dedicated',
        '无保存密码且有已托管私钥，重新打开详情优先使用专用密钥',
      )
    }

    await authenticate('W06-102')
    await authenticate('W06-106')
    async function prepare() {
      const {
        res,
        data: next,
        after: read,
      } = await write(
        credentials + '/rotate',
        'POST',
        () => activate(rotate),
        (body) => body.expectedRevision === data.revision && Object.keys(body).length === 1,
      )
      await candidate.waitFor()
      check(
        'W06-113',
        res.ok() &&
          next.revision === data.revision + 1 &&
          next.id &&
          read.candidate?.id === next.id &&
          read.active.fingerprint === data.fingerprint &&
          (await active.inputValue()) === data.publicKey &&
          (await candidate.inputValue()) === next.publicKey,
        '按生效修订产生候选，页面和服务同时保留旧公钥与待验证公钥',
      )
      return next
    }
    const first = await prepare()
    const removed = await write(
      credentials + '/candidates/' + encodeURIComponent(first.id),
      'DELETE',
      () => activate(button(detail, '取消更换')),
      (body) => !body,
    )
    await rotate.waitFor()
    check(
      'W06-116',
      removed.res.ok() &&
        removed.data.accepted &&
        !removed.after.candidate &&
        removed.after.active.fingerprint === data.fingerprint &&
        !(await candidate.count()),
      '只删除本次候选，仍保留已生效公钥和再次更换入口',
    )
    const second = await prepare()
    assert.ok(first.id !== second.id && first.fingerprint !== second.fingerprint)
    await authenticate('W06-115', second)
  }
  assert.equal(writes.length, mode === 'rust' ? 3 : 11)
}
await pair(() => fixture(false, run, permit))
