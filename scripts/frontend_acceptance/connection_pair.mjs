// A private target created by connection_pair.py. No SSH secret is sent to this page.
import {
  api,
  narrow,
  password,
  origin,
  button,
  field,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'

const list = api + 'targets'
const dialog = (page, name) => page.getByRole('dialog', { name, exact: true })
const wait = (page, url, method = 'GET') =>
  page.waitForResponse((res) => res.url() === url && res.request().method() === method)
let root
const permit = (request) =>
  !!root &&
  request.method() === 'POST' &&
  ['/disconnect', '/reconnect', '/recovery'].some((path) => request.url() === root + path)

async function run(page, writes, activate) {
  await page.goto(origin)
  const initial = wait(page, list)
  await login(page, 'admin', password, activate)
  const targets = (await (await initial).json()).items
  check(
    'FE3.owner',
    targets.length === 1 && targets[0].label === 'isolated-detail' && targets[0].connectionState === 'online',
    '临时所有者仅有一个已验证在线目标',
  )
  root = list + '/' + encodeURIComponent(targets[0].id)
  const panel = dialog(page, '连接管理')
  const card = panel.locator('.environment-card').filter({ hasText: 'isolated-detail' })
  const detail = dialog(page, '连接详情')
  const state = card.locator('.device-state')
  async function open() {
    if (narrow) await activate(button(page, '展开导航侧栏'))
    await activate(button(page, '连接管理'))
    await card.waitFor({ state: 'visible' })
  }
  const indicator = page.locator('.account-connection-text').filter({ hasText: '有可用设备已连接' }).first()
  await indicator.waitFor({ state: 'attached' })
  check(
    'W06-024',
    (await indicator.textContent()).trim() === '有可用设备已连接',
    '账户入口的可访问说明与已验证在线设备一致',
  )
  await open()
  check(
    narrow ? 'W06-003' : 'W06-001',
    (await panel.isVisible()) &&
      (await card.count()) === 1 &&
      (await state.getAttribute('data-state')) === 'online',
    '从当前视口的导航打开连接管理，卡片与服务端在线状态一致',
  )
  const refresh = wait(page, list)
  await activate(button(panel, '刷新连接列表'))
  const reloaded = await (await refresh).json()
  check(
    narrow ? 'W06-127' : 'W06-010',
    reloaded.items[0].id === targets[0].id && writes.length === 1,
    '明确刷新只读取已授权目标，除登录外无写入',
  )
  const search = field(panel, '搜索连接')
  await search.fill('not-an-actual-target')
  await card.waitFor({ state: 'hidden' })
  // The local filter can hide the card before the refresh has left its loading state.
  const empty = panel.getByText('没有符合条件的连接。', { exact: true })
  await empty.waitFor({ state: 'visible' })
  check(
    'W06-021',
    (await panel.locator('.environment-card:visible').count()) === 0 &&
      (await empty.isVisible()) &&
      (await search.inputValue()) === 'not-an-actual-target' &&
      (await search.evaluate((el) => el.ownerDocument.activeElement === el)) &&
      writes.length === 1,
    '本地筛选没有匹配目标，刷新结束显示空结果，卡片隐藏、输入保留焦点且没有写入',
  )
  await search.fill(' ISOLATED ')
  await card.waitFor({ state: 'visible' })
  check(
    'W06-018',
    (await card.isVisible()) &&
      (await panel.locator('.environment-list-head small').innerText()).trim() === '1 / 1' &&
      writes.length === 1,
    '输入名称前缀恢复匹配结果，没有写入',
  )
  await search.fill('')
  async function details() {
    const trigger = button(card, '详情')
    // A mounted offline card also reads H079. Only consider requests started
    // after the trusted click, even if the older card response arrives later.
    const marker = 'connection_pair: details click'
    await trigger.evaluate((el, message) => {
      el.addEventListener(
        'click',
        (event) => {
          if (event.isTrusted) console.debug(message)
        },
        { capture: true, once: true },
      )
    }, marker)
    let clicked = false
    const observe = (message) => {
      if (message.type() === 'debug' && message.text() === marker) clicked = true
    }
    let firstStatus
    const credentials = new Set()
    const capture = (request) => {
      if (!clicked || request.method() !== 'GET') return
      if (request.url() === root + '/status') firstStatus ??= request
      if (request.url() === root + '/credentials') credentials.add(request)
    }
    page.on('console', observe)
    page.on('request', capture)
    try {
      const [result, saved] = await Promise.all([
        page.waitForResponse((r) => r.request() === firstStatus).then((r) => r.json()),
        completedRead(page, credentials),
        activate(trigger),
      ])
      await detail.locator('.connection-detail-state').waitFor()
      return { result, saved }
    } finally {
      page.off('request', capture)
      page.off('console', observe)
    }
  }
  const { result, saved } = await details()
  check(
    narrow ? 'W06-141' : 'W06-036',
    (await detail.getByText('isolated-detail', { exact: true }).isVisible()) &&
      result.targetId === targets[0].id,
    '详情目标与卡片一致',
  )
  check(
    'W06-043',
    result.state === 'online' &&
      !!result.connectionEpoch &&
      !!saved.savedPassword?.revision &&
      (await detail.locator('.connection-detail-state').getAttribute('data-state')) === 'online',
    '详情更新状态和凭据版本，显示当前代次已连接',
  )
  await detail.getByText(result.binding.hostFingerprint, { exact: true }).waitFor()
  const text = await detail.innerText()
  check(
    'W06-056',
    text.includes(result.binding.linuxUser + '@' + result.binding.address) &&
      text.includes(String(result.binding.port)) &&
      text.includes(result.binding.hostFingerprint),
    '用户名、回环地址、端口和主机指纹与服务器绑定一致',
  )
  const diagnosis = detail.locator('.connection-diagnostics')
  const expand = diagnosis.locator('summary')
  await activate(expand)
  check(
    narrow ? 'W06-143' : 'W06-057',
    (await diagnosis.locator('dl').isVisible()) && (await diagnosis.evaluate((el) => el.open)),
    '展开诊断显示链路数据',
  )
  await activate(expand)
  check(
    narrow ? 'W06-144' : 'W06-058',
    !(await diagnosis.locator('dl').isVisible()) && !(await diagnosis.evaluate((el) => el.open)),
    '收起诊断内容，不发起写操作',
  )
  const policy = detail.locator('.recovery-policy')
  check(
    'W06-083',
    (await policy.inputValue()) === 'legacy' && result.recoveryPolicy === 'legacy',
    '初始短时恢复策略与服务一致',
  )
  const recovery = root + '/recovery'
  let revision = result.recoveryRevision
  async function change(value, id) {
    const reply = wait(page, recovery, 'POST')
    await policy.selectOption(value)
    const response = await reply
    const body = response.request().postDataJSON()
    const updated = await response.json()
    await page.waitForFunction((expected) => {
      const select = document.querySelector('.recovery-policy')
      return select && !select.disabled && select.value === expected
    }, value)
    check(
      id,
      response.ok() &&
        Object.keys(body).sort().join() === 'connectionEpoch,expectedRevision,policy' &&
        body.policy === value &&
        body.expectedRevision === revision &&
        body.connectionEpoch === result.connectionEpoch &&
        updated.targetId === targets[0].id &&
        updated.recoveryRevision === revision + 1 &&
        updated.recoveryPolicy === value &&
        updated.connectionEpoch === result.connectionEpoch,
      '显式选择 ' + value + '，使用刚读取的代次和修订，回复只前进一版',
    )
    revision = updated.recoveryRevision
  }
  await change('enabled', 'W06-084')
  await change('disabled', 'W06-085')
  await change('legacy', 'W06-083')
  await activate(button(detail, '关闭连接详情'))
  await detail.waitFor({ state: 'detached' })
  check(
    narrow ? 'W06-145' : 'W06-037',
    (await card.isVisible()) && writes.length === 4 && writes.slice(1).every((url) => url === recovery),
    '关闭详情回到连接列表，除三次明确选择外无额外写操作',
  )
  const confirm = dialog(page, '断开连接')
  async function ask() {
    const before = wait(page, root + '/status')
    await activate(button(card, '断开'))
    const value = await (await before).json()
    await confirm.waitFor()
    check(
      narrow ? 'W06-136' : 'W06-028',
      value.connectionEpoch === result.connectionEpoch &&
        (await confirm.innerText()).includes('所有页面') &&
        (await confirm.innerText()).includes('任务继续运行') &&
        writes.length === 4,
      '确认前读回代次，提示所有页面受影响，任务继续运行，未发送断开',
    )
  }
  await ask()
  await activate(button(confirm, '取消'))
  await confirm.waitFor({ state: 'detached' })
  check(
    narrow ? 'W06-137' : 'W06-029',
    (await state.getAttribute('data-state')) === 'online' && writes.length === 4,
    '取消后仍在线，无断开写入',
  )
  await ask()
  const disconnect = wait(page, root + '/disconnect', 'POST')
  await activate(button(confirm, '断开连接'))
  const reply = await disconnect
  const body = reply.request().postDataJSON()
  const offline = await reply.json()
  await card.locator('.device-state[data-state="offline"]').waitFor()
  check(
    narrow ? 'W06-139' : 'W06-034',
    reply.ok() &&
      Object.keys(body).join() === 'connectionEpoch' &&
      body.connectionEpoch === result.connectionEpoch &&
      offline.manuallyDisconnected &&
      offline.state === 'offline' &&
      writes.length === 5,
    '确认后仅对已核对代次断开一次，服务和卡片均离线',
  )
  await page.reload()
  await page.locator('.workspace').waitFor()
  await open()
  const { result: observed } = await details()
  await detail.getByText('已手动断开，请手动连接。', { exact: true }).waitFor()
  check(
    'W06-086',
    observed.state === 'offline' &&
      observed.manuallyDisconnected &&
      observed.recoveryRevision === revision &&
      observed.recoveryPolicy === 'legacy' &&
      (await policy.locator('option[value="enabled"]').isDisabled()) &&
      writes.length === 5,
    '刷新后仍手动断开，策略修订保持，离线不能开启延长恢复，未自动连接',
  )
  await activate(button(detail, '关闭连接详情'))
  await detail.waitFor({ state: 'detached' })
  const restore = wait(page, root + '/reconnect', 'POST')
  await activate(button(card, '连接'))
  const response = await restore
  const request = response.request().postDataJSON()
  const accepted = await response.json()
  await card.locator('.device-state[data-state="online"]').waitFor()
  const { result: online, saved: current } = await details()
  check(
    narrow ? 'W06-140' : 'W06-025',
    response.ok() &&
      ['online', 'connecting'].includes(accepted.state) &&
      accepted.targetId === online.targetId &&
      !!current.savedPassword?.revision &&
      Object.keys(request).join() === 'operationId' &&
      !!request.operationId &&
      online.connectionEpoch &&
      online.connectionEpoch !== result.connectionEpoch &&
      !online.manuallyDisconnected &&
      online.state === 'online' &&
      writes.length === 6,
    '只发送新操作号，显式重连恢复在线，生成新代次，解除手动断开',
  )
}
await pair(() => fixture(narrow, run, permit))

// When H079 reports a new connection, the editor can cancel a credential
// read after its headers arrived. Only the completed response has a body.
async function completedRead(page, eligible) {
  const request = await page.waitForEvent('requestfinished', (r) => eligible.has(r))
  const response = await request.response()
  if (!response?.ok()) throw new Error('Credential read did not succeed')
  return response.json()
}
