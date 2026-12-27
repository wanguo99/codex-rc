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
const permit = () => false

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
  check(
    'W06-021',
    (await panel.locator('.environment-card:visible').count()) === 0 &&
      (await panel.getByText('没有符合条件的连接。', { exact: true }).isVisible()) &&
      (await search.inputValue()) === 'not-an-actual-target',
    '本地筛选没有匹配目标，卡片隐藏',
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
    const status = wait(page, root + '/status')
    const credentials = wait(page, root + '/credentials')
    await activate(button(card, '详情'))
    const result = await (await status).json()
    const saved = await (await credentials).json()
    await detail.locator('.connection-detail-state').waitFor()
    return { result, saved }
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
  await activate(button(detail, '关闭连接详情'))
  await detail.waitFor({ state: 'detached' })
  check(
    narrow ? 'W06-145' : 'W06-037',
    (await card.isVisible()) && writes.length === 1,
    '关闭详情回到连接列表，无额外写操作',
  )
}
await pair(() => fixture(narrow, run, permit))
