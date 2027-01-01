// No system clipboard or commands. Use an isolated virtual clipboard, disposable
// managed policy metadata, no job runner, and an allowlist for configure only.
import assert from 'node:assert/strict'
import { api, button, check, fixture, login, mode, origin, pair, password } from './registry_fixture.mjs'

const managed = mode === 'python'
const path = api + 'admin/updates'
const focused = (el) => el.evaluate((el) => el === document.activeElement)
const hidden = (el) => el.waitFor({ state: 'detached' })
const permit = (req) => {
  if (!managed || req.url() !== path || req.method() !== 'POST') return false
  const body = req.postDataJSON(),
    settings = body.settings
  return (
    body.action === 'configure' &&
    body.target === null &&
    !!body.operationId &&
    !!settings &&
    ['auto', 'notify'].includes(settings.strategy) &&
    settings.confirmAutomatic === (settings.strategy === 'auto') &&
    ['stable', 'preview'].includes(settings.channel) &&
    ['daily', 'weekly'].includes(settings.period)
  )
}
async function panels(touch, page, writes, activate) {
  const updates = []
  page.on('response', (response) => {
    if (response.url() === path) updates.push(response)
  })
  await page.goto(origin)
  await login(page, 'admin', password, activate)
  const drawer = button(page, '展开导航侧栏'),
    rail = page.locator('.tool-rail')
  const display = async () => {
    if (touch) await activate(drawer)
  }
  const entry = (name) => button(rail, name)
  const dialog = (name) => page.getByRole('dialog', { name, exact: true })
  const tutorial = dialog('使用教程'),
    connections = dialog('连接管理'),
    version = dialog('版本信息'),
    settings = dialog('系统设置')
  const guide = entry('使用教程'),
    closeGuide = button(tutorial, '关闭使用教程')
  const brand = rail.getByRole('button', { name: /^Codex RC v/ }),
    closeVersion = button(version, '关闭版本信息')
  const switchTo = async (name) => {
    await display()
    await activate(entry(name))
    await dialog(name).waitFor()
  }
  const guideTab = (name) => tutorial.getByRole('tab', { name, exact: true })
  const backdrop = async (panel) => {
    const bg = panel.locator('..')
    const position = { x: 3, y: 3 }
    if (touch) await bg.tap({ position })
    else await bg.click({ position })
    await hidden(panel)
  }
  await page.evaluate(() => {
    window.copies = []
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        async writeText(text) {
          window.copies.push(text)
        },
      },
    })
  })
  if (!touch) {
    await activate(entry('固定侧栏'))
    await switchTo('系统设置')
    await settings.getByRole('tab', { name: '外观', exact: true }).waitFor()
    await switchTo('连接管理')
    check(
      'W07-085',
      !(await settings.count()) && (await entry('连接管理').getAttribute('aria-expanded')) === 'true',
      '从系统设置直接切至连接管理，卸载设置，侧栏标记正确',
    )
  }
  await switchTo('使用教程')
  await guideTab('Linux 平台').waitFor()
  check(
    touch ? 'W24-467' : 'W24-465',
    (await focused(closeGuide)) &&
      !(await connections.count()) &&
      (touch
        ? (await tutorial.getAttribute('aria-modal')) === 'true' && !(await rail.isVisible())
        : (await guide.getAttribute('aria-current')) === 'page'),
    '从侧栏打开独立教程，关闭按钮获焦，手机收起抽屉且有模态语义',
  )
  for (const [tab, label, id, expected] of [
    ['FRP', '外部 HTTPS 验证', 'W24-548', 'curl --fail https://rc.example.com:16202/api/v2/health/ready'],
    ['Tailscale', '验证本地 HTTPS', 'W24-559', 'curl --fail https://127.0.0.1:6202/api/v2/health/ready'],
    [
      'Tailscale',
      '检查网络及外部 HTTPS（替换域名）',
      'W24-562',
      'tailscale status\ntailscale serve status\ncurl --fail https://rc-node.example.ts.net/api/v2/health/ready',
    ],
  ]) {
    await activate(guideTab(tab))
    const copy = button(tutorial, '复制' + label + '命令')
    const before = await page.evaluate(() => window.copies.length)
    await activate(copy)
    const copied = await page.evaluate(() => window.copies)
    check(
      id,
      copied.length === before + 1 &&
        copied.at(-1) === expected &&
        (await copy.innerText()).trim() === '已复制' &&
        writes.length === 1,
      '模拟剪贴板仅收到当前示例的原文，按钮给出已复制反馈，无实际执行或外部请求',
    )
  }
  if (!touch) {
    await activate(guide)
    await hidden(tutorial)
    assert.equal(await guide.getAttribute('aria-current'), null)
    await guide.press('Enter')
    await guideTab('Linux 平台').waitFor()
    check(
      'W24-468',
      (await guideTab('Linux 平台').getAttribute('aria-selected')) === 'true',
      '侧栏再点收回教程，取消高亮，重开回到 Linux',
    )
    check('W24-466', await focused(closeGuide), '侧栏回车进入教程，聚焦关闭按钮。无会话草稿')
    await closeGuide.press('Enter')
    await hidden(tutorial)
    check('W24-472', await focused(guide), '键盘关闭后焦点回到侧栏教程入口')
    await switchTo('使用教程')
    await switchTo('连接管理')
    check(
      'W24-469',
      !(await tutorial.count()) && writes.length === 1,
      '教程切换到连接管理，卸载原内容，不执行示例',
    )
    await switchTo('使用教程')
  }
  await activate(closeGuide)
  await hidden(tutorial)
  check(touch ? 'W24-471' : 'W24-470', await focused(touch ? drawer : guide), '关闭按钮退出教程并聚焦原入口')
  await switchTo('使用教程')
  await closeGuide.focus()
  await page.evaluate(() => {
    window.escapes = 0
    window.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') window.escapes++
    })
  })
  await page.keyboard.press('Escape')
  await hidden(tutorial)
  check('W24-473', await page.evaluate(() => window.escapes === 0), '面板内 Escape 直接关闭，窗口未接到该键')
  await switchTo('使用教程')
  await backdrop(tutorial)
  check(
    touch ? 'W24-475' : 'W24-474',
    await focused(touch ? drawer : guide),
    '教程空白遮罩一次按放关闭并恢复焦点',
  )
  const showVersion = async (keyboard) => {
    await display()
    if (keyboard) await brand.press('Enter')
    else await activate(brand)
    await version.getByText(/^当前版本 v/).waitFor()
  }
  if (!touch) await switchTo('系统设置')
  await showVersion(false)
  check(
    touch ? 'W24-592' : 'W24-590',
    !(await settings.count()) &&
      (touch
        ? (await version.getAttribute('aria-modal')) === 'true' && !(await rail.isVisible())
        : (await brand.getAttribute('aria-expanded')) === 'true'),
    '进入版本信息收回原面板，显示当前前端发行版本，手机不保留抽屉',
  )
  const link = version.getByRole('link', { name: /GitHub 仓库/ })
  check(
    'W24-601',
    (await link.getAttribute('href')) === 'https://github.com/wanguo99/codex-rc' &&
      (await link.getAttribute('target')) === '_blank' &&
      (await link.getAttribute('rel')) === 'noopener noreferrer',
    '验证仓库链接属性，不访问外部站点',
  )
  if (touch) {
    await closeVersion.focus()
    await page.keyboard.press('Shift+Tab')
    check('W24-599', await focused(link), '手机从关闭按钮反向循环至仓库链接')
    await page.keyboard.press('Tab')
    check('W24-600', await focused(closeVersion), '手机从仓库链接正向循环至关闭按钮')
  }
  let state, date
  if (managed) {
    assert.equal(updates.length, 1)
    state = await updates[0].json()
    assert.ok(
      state.managed && state.configurable && state.operationId === null && !state.latest && !state.error,
    )
    assert.equal(state.channel, touch ? 'preview' : 'stable')
    const detail = version.getByText(touch ? /含预发布版/ : /稳定版/)
    const info = await detail.innerText()
    date = state.checkedAt
      ? await page.evaluate((sec) => new Date(sec * 1000).toLocaleString(), state.checkedAt)
      : null
    check(
      touch ? 'W24-604' : 'W24-603',
      state.currentCommit.startsWith('01234567') &&
        info.includes('01234567') &&
        (touch ? !date && info.includes('尚未检查') : !!date && info.includes(date)),
      '读取临时构建元数据，显示通道、八位提交与检查时间或未检查占位',
    )
    if (!touch)
      check(
        'W24-609',
        await version.getByText('已是最新版本', { exact: true }).isVisible(),
        '夹具记录已检查且没有候选，显示已是最新版本',
      )
  } else {
    check(
      'H006.blocked',
      !updates.length && !(await button(version, '检查更新').count()),
      'Rust 未声明管理更新能力，版本页不提供检查或安装操作',
    )
  }
  await activate(closeVersion)
  await hidden(version)
  check(
    touch ? 'W24-595' : 'W24-594',
    await focused(touch ? drawer : brand),
    '未启动安装时关闭版本信息并恢复焦点',
  )
  if (!touch) {
    await showVersion(true)
    check('W24-591', await focused(closeVersion), '键盘进入版本信息聚焦关闭按钮')
    await activate(brand)
    await hidden(version)
    check(
      'W24-593',
      updates.length === Number(managed) &&
        writes.length === 1 &&
        (await brand.getAttribute('aria-expanded')) === 'false',
      '同一侧栏版本号收回面板，无检查和安装',
    )
  }
  await showVersion(false)
  await closeVersion.press('Escape')
  await hidden(version)
  check('W24-596', await focused(touch ? drawer : brand), 'Escape 退出版本信息，原入口重新获焦')
  await showVersion(false)
  await backdrop(version)
  check(
    touch ? 'W24-598' : 'W24-597',
    await focused(touch ? drawer : brand),
    '空白遮罩主指针按放关闭版本面板',
  )
  await switchTo('系统设置')
  const tab = (name) => settings.getByRole('tab', { name, exact: true })
  await activate(tab('更新'))
  const save = button(settings, '保存更新策略'),
    strategy = settings.getByLabel('升级操作'),
    period = settings.getByLabel('版本检测周期'),
    channel = settings.getByLabel('更新通道')
  if (!managed) {
    check(
      'H007.blocked',
      !(await save.count()) && !(await strategy.count()) && !updates.length && writes.length === 1,
      'Rust 不展示策略保存，没有管理更新读写',
    )
    return
  }
  await period.waitFor()
  const status = settings.getByRole('status')
  if (touch)
    check('W24-625', await status.filter({ hasText: '尚未检查' }).isVisible(), '无检查记录只显示尚未检查')
  else
    check(
      'W24-624',
      await status.filter({ hasText: '已是最新版本' }).filter({ hasText: date }).isVisible(),
      '策略页显示已是最新和本地检查时间',
    )
  check(
    'W24-631',
    await settings.getByText(/策略对整台服务器生效/).isVisible(),
    '托管策略明确影响整台服务器，未配置本地发布源',
  )
  const confirm = settings.getByRole('checkbox', { name: /允许服务器/ }),
    saved = settings.getByText('更新策略已保存', { exact: true })
  await strategy.selectOption('auto')
  check(
    'W24-641',
    (await save.isDisabled()) &&
      (await confirm.isVisible()) &&
      (await settings.getByText(/退出登录后授权仍有效/).isVisible()),
    '临时无安装器的夹具选择自动策略，提示重启和授权范围，未勾选时拒绝提交',
  )
  await activate(confirm)
  check('W24-642', (await save.isEnabled()) && writes.length === 1, '勾选只开放提交，未自动写入')
  await activate(confirm)
  check('W24-643', (await save.isDisabled()) && writes.length === 1, '撤回草稿确认后重新禁用提交')
  await activate(confirm)
  await period.selectOption('weekly')
  check(
    'W24-644',
    !(await confirm.isChecked()) && (await save.isDisabled()),
    '周期切换撤销先前的临时授权勾选',
  )
  await activate(tab('外观'))
  await activate(tab('更新'))
  check(
    'W24-645',
    (await period.inputValue()) === 'weekly' && (await strategy.inputValue()) === 'auto',
    '切换设置分类保留未提交草稿',
  )
  const submit = async () => {
    const [response] = await Promise.all([page.waitForResponse(path), activate(save)])
    assert.equal(response.request().method(), 'POST')
    return { response, request: response.request().postDataJSON() }
  }
  await activate(confirm)
  const first = await submit()
  const applied = await first.response.json()
  await saved.waitFor()
  check(
    'W24-648',
    first.response.status() === 202 &&
      first.request.settings.revision === state.revision &&
      first.request.settings.channel === state.channel &&
      first.request.settings.strategy === 'auto' &&
      first.request.settings.confirmAutomatic &&
      applied.revision === first.request.operationId &&
      applied.period === 'weekly' &&
      applied.operationId === null,
    '仅 configure 临时目录，服务端确认修订和本次操作号相同，未建立更新任务',
  )
  check(
    'W24-649',
    !(await confirm.isChecked()) && (await save.isDisabled()) && (await saved.isVisible()),
    '成功后重置临时授权勾选，须重新确认',
  )
  await activate(confirm)
  const again = await submit()
  const error = settings.getByRole('alert').filter({ hasText: /更新任务进行中或设置已变更/ })
  await error.waitFor()
  check(
    'W24-781',
    again.response.status() === 409 &&
      again.request.operationId !== first.request.operationId &&
      again.request.settings.revision === applied.revision &&
      again.request.settings.confirmAutomatic &&
      (await confirm.isChecked()) &&
      !(await saved.count()) &&
      updates.length === 3,
    '临时策略文件锁冲突使第二次 configure 真实返回 409，确认仍勾选，旧成功提示撤下，无重发',
  )
  await strategy.selectOption('notify')
  check(
    'W24-639',
    (await settings.getByText(/发现新版时显示红点/).isVisible()) && !(await confirm.count()),
    '切回仅提示，升级时机由管理员决定',
  )
  await period.selectOption('daily')
  await channel.selectOption(touch ? 'stable' : 'preview')
  const last = await submit()
  const restored = await last.response.json()
  await saved.waitFor()
  check(
    'H007.restore',
    last.response.status() === 202 &&
      restored.strategy === 'notify' &&
      restored.revision === last.request.operationId &&
      restored.operationId === null &&
      updates.length === 4 &&
      writes.length === 4 &&
      !(await error.count()),
    '临时策略恢复仅提示，全程没有检查、安装或其它写入',
  )
}

await pair(async () => {
  for (const touch of [false, true])
    await fixture(touch, (page, writes, activate) => panels(touch, page, writes, activate), permit)
})
