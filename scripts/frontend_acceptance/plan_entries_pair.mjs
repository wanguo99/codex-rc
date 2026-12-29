// One authorized browser and two raw native identities, one attached and
// one historical. Only login and the active thread's reading state can write.
import {
  api,
  narrow,
  mode,
  password,
  origin,
  login,
  fixture,
  pair,
  button,
  check,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
import { setTimeout as wait } from 'node:timers/promises'
const { select, permit } = readerAccess()
const sections = { plan: '工作计划', goal: '任务目标' }
async function run(page, writes, activate, requireCurrent = false) {
  const rust = mode === 'rust' && !requireCurrent
  // Exercise fallback copy without involving the system clipboard.
  await page.addInitScript(() => {
    const info = (window.sink = { main: [], fallback: [] })
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        async writeText(text) {
          info.main.push(text)
          info.focus = document.activeElement
          const s = document.getSelection(),
            r = document.createRange()
          r.selectNodeContents(document.querySelector('.task-sample'))
          s.removeAllRanges()
          s.addRange(r)
          info.anchor = r.startContainer
          info.offset = r.endOffset
          throw Error()
        },
      },
    })
    document.execCommand = (cmd) => {
      const field = (info.field = document.activeElement)
      info.fallback.push(
        cmd === 'copy' &&
          field instanceof HTMLTextAreaElement &&
          field.readOnly &&
          field.selectionStart === 0 &&
          field.selectionEnd === field.value.length
          ? field.value
          : null,
      )
      return true
    }
  })
  const initial = page.waitForResponse(api + 'targets')
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const t = (await (await initial).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(t.id)
  const row = (title) => page.locator('.thread-entry').filter({ has: page.getByText(title, { exact: true }) })
  const live = 'alpha current',
    history = 'alpha history'
  await row(history).waitFor()
  const raw = await row(live).getAttribute('data-thread-id')
  const saved = await row(history).getAttribute('data-thread-id')
  const path = select(base, raw)
  const thread = (id) => base + '/threads/' + encodeURIComponent(id)
  const calls = []
  page.on('request', (q) => {
    if (q.url().startsWith(base) && q.url().includes('/details')) calls.push(q)
  })
  const more = button(page, '当前会话更多操作')
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  const access = button(page.locator('.chat-header'), '工作计划')
  const panel = (key) => page.getByRole('dialog', { name: sections[key], exact: true })
  const held = Promise.withResolvers()
  let blocking = true,
    waiting = 0
  await page.route(path + '/control', async (route) => {
    if (route.request().method() !== 'GET') return route.fallback()
    if (blocking) {
      waiting++
      await held.promise
    }
    await route.fallback()
  })
  const body = page.waitForResponse((r) => r.url().startsWith(path + '/transcript?'))
  body.catch(() => undefined)
  await activate(row(live).locator('.thread-row'))
  const transcript = await (await body).json()
  const epoch = transcript.epoch
  await page.locator('.chat .transcript').getByText('alpha paired message', { exact: true }).waitFor()
  const open = async (section, key, id, keyPress, hook) => {
    const title = sections[key]
    const start = calls.length
    const parent = section && menu.getByRole('region', { name: section, exact: true })
    if (parent) {
      await activate(more)
      await parent.locator('.menu-action').first().waitFor()
      if (section === '全部操作' && (await button(parent, '展开全部操作').isVisible()))
        await activate(button(parent, '展开全部操作'))
    }
    const trigger = parent ? button(parent, title) : access
    await trigger.waitFor()
    const link = await trigger.elementHandle()
    const url = thread(id) + '/details?section=' + key
    const response = page.waitForResponse(url)
    response.catch(() => undefined)
    if (keyPress) {
      await trigger.focus()
      if (!(await link.evaluate((el) => el === document.activeElement))) throw Error()
      await page.keyboard.press(keyPress)
    } else await activate(trigger)
    const r = await response
    const data = await r.json()
    const view = panel(key)
    await view.getByRole('heading', { name: title, exact: true }).waitFor()
    const cold = id === saved
    if (key === 'plan') {
      if (cold) await view.getByText('暂无已保存的阶段记录。', { exact: true }).waitFor()
      else await view.getByText('还没有方案', { exact: true }).waitFor()
    } else if (rust) await view.getByText(/当前后台暂时无法提供目标信息/).waitFor()
    else await button(view, '创建目标').waitFor()
    const hidden = parent
      ? await link.evaluate((el) => {
          const layer = el.closest('.session-menu-scrim')
          return el.isConnected && layer?.inert && layer.getAttribute('aria-hidden') === 'true'
        })
      : !(await page.locator('.session-menu-scrim').count())
    const scoped =
      r.ok() &&
      !r.headers()['x-rc-stub'] &&
      r.request().method() === 'GET' &&
      r.request().headers()['x-rc-device'] === deviceId &&
      data.epoch === epoch &&
      data.targetId === t.id &&
      data.threadId === id &&
      data.thread.id === id &&
      calls.length === start + 1 &&
      calls.at(-1) === r.request() &&
      (await view.locator('.task-title p').innerText()) === (cold ? history : live) &&
      !data.children &&
      data.plan == null &&
      data.adoptedProposal == null &&
      data.proposal == null &&
      (key === 'goal' && !rust ? data.goal?.goal === null : data.goal === null)
    if (hook) await hook({ scoped, hidden, data, view, cold, link })
    await activate(button(view, '关闭' + title))
    await view.waitFor({ state: 'detached' })
    await link.dispose()
    return scoped && hidden
  }
  const covered = await open('常用操作', 'plan', raw, undefined, async ({ scoped, hidden, view, data }) => {
    const unready = button(view, '开启 Plan')
    check(
      'W19-043',
      scoped &&
        hidden &&
        data.thread.attached &&
        !data.lastPlan &&
        (await view.getByText('还没有方案', { exact: true }).isVisible()),
      '按 plan 读取当前会话，外层、内嵌编号与标题相符，未混入其他分区或虚构方案',
    )
    check(
      'W19-518.wait',
      waiting > 0 && (await unready.isVisible()) && (await unready.isDisabled()),
      '已接入的控制快照仍在途，浮窗计划开关可见但禁用',
    )
    const arrived = page.waitForResponse(path + '/control')
    arrived.catch(() => undefined)
    blocking = false
    held.resolve()
    const result = await arrived
    if (!result.ok()) throw Error()
    const sample = await view.locator('.task-sample').innerText()
    const copy = button(view, '复制计划示例')
    await copy.focus()
    await activate(copy)
    await view.getByText('已复制，请回到对话粘贴。', { exact: true }).waitFor()
    check(
      'W19-168',
      !!sample &&
        (await page.evaluate((expected) => {
          const x = window.sink,
            selection = document.getSelection()
          if (selection.rangeCount !== 1) return false
          const r = selection.getRangeAt(0)
          return (
            x.main.length === 1 &&
            x.main[0] === expected &&
            x.fallback.length === 1 &&
            x.fallback[0] === expected &&
            !x.field.isConnected &&
            document.activeElement === x.focus &&
            x.anchor === r.startContainer &&
            r.startOffset === 0 &&
            x.offset > 0 &&
            x.offset === r.endOffset
          )
        }, sample)),
      '计划示例复制受限后改用页面内兼容接口，临时只读字段覆盖完整示例，结束后恢复焦点和原选区并提示粘贴',
    )
  })
  check(
    narrow ? 'W19-013' : 'W19-010',
    covered,
    '常用操作' +
      (narrow ? '轻点' : '点击') +
      '工作计划，只读 plan，原按钮与菜单保留并设置 inert 和 aria-hidden',
  )
  const goal = await open('常用操作', 'goal', raw, undefined, async ({ scoped, hidden, data, view }) => {
    check(
      'W19-044',
      scoped &&
        hidden &&
        data.thread.attached &&
        (rust ? !(await button(view, '创建目标').count()) : data.goal.creationModes === true),
      '仅查询 goal 分区和当前会话，' +
        (rust
          ? 'Rust 未返回目标能力，隐藏编辑入口'
          : (mode === 'rust' ? 'Rust' : 'Python') + ' 返回已核实的空目标和可创建能力'),
    )
  })
  check(
    narrow ? 'W19-014' : 'W19-011',
    goal,
    '常用操作' + (narrow ? '轻点' : '点击') + '任务目标，只读 goal，原按钮与菜单隐藏并暂停交互',
  )
  for (const [section, key, id, kind] of [
    ['全部操作', 'plan', narrow ? 'W19-514' : 'W19-511'],
    ['全部操作', 'goal', narrow ? 'W19-515' : 'W19-512'],
    ...(narrow
      ? []
      : [
          ['全部操作', 'plan', 'W19-679', 'Enter'],
          ['全部操作', 'goal', 'W19-680', 'Enter'],
          ['全部操作', 'plan', 'W19-682', 'Space'],
          ['全部操作', 'goal', 'W19-683', 'Space'],
          ['常用操作', 'plan', 'W19-685', 'Enter'],
          ['常用操作', 'goal', 'W19-686', 'Enter'],
          ['常用操作', 'plan', 'W19-688', 'Space'],
          ['常用操作', 'goal', 'W19-689', 'Space'],
        ]),
  ]) {
    const shown = await open(section, key, raw, kind)
    check(
      id,
      shown,
      section +
        (kind || (narrow ? '轻点' : '点击')) +
        '打开' +
        sections[key] +
        '，只读 ' +
        key +
        ' 分区，保留原按钮，背后菜单不可交互并对辅助技术隐藏',
    )
  }
  if (narrow) await activate(button(page, '返回会话列表'))
  await activate(row(history).locator('.thread-row'))
  await button(page, '恢复会话').waitFor()
  const cold = await open('常用操作', 'plan', saved, undefined, async ({ scoped, hidden, data, view }) => {
    check(
      'W19-518.cold',
      scoped &&
        hidden &&
        !data.thread.attached &&
        !!(await view.locator('.progress-body [role=status]').first().innerText()).trim() &&
        !(await view
          .getByRole('button', { name: /继续讨论|创建目标|创建或执行|子智能体|更新计划|生成计划/ })
          .count()) &&
        !(await view.locator('.plan-controls').count()) &&
        (await button(view, '刷新').isEnabled()) &&
        (await button(page, '恢复会话').isVisible()),
      '未接入历史工作计划只读，允许刷新与手动恢复，不渲染计划操作区',
    )
  })
  check('W19-016', cold, '历史菜单打开工作计划，仅查询已授权历史的 plan，保留只读提示与恢复入口')
  const fromHeader = await open(null, 'plan', saved)
  check(
    narrow ? 'W19-489.empty' : 'W19-488.empty',
    fromHeader && (await button(page, '恢复会话').isVisible()),
    '从未接入历史的标题栏打开工作计划，读取历史分区并保留手动恢复，此处没有已保存阶段',
  )
  check(
    'FE8.entries.readonly',
    writes.every(
      (u) => u === api + 'auth/login' || u === base + '/preferences' || u.startsWith(path + '/reading?'),
    ),
    '未创建目标、更新设置、执行原生动作或唤醒未加载的历史条目',
  )
}
export { run, permit }
if (process.argv[1] === import.meta.filename) await pair(() => fixture(narrow, run, permit))
