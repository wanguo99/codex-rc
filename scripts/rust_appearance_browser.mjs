// P5-08. Traffic stays on the synthetic origin. Drop replies only after the real PUT.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { createRequire } from 'node:module'
import { createInterface } from 'node:readline'

const lines = createInterface({ input: process.stdin })[Symbol.asyncIterator]()
const receive = async () => JSON.parse((await lines.next()).value)
const button = (root, name) => root.getByRole('button', { name, exact: true })
let stage = 'initial'

async function run() {
  const { url, digest, password, popup } = await receive()
  const { origin, port, host } = new URL(url)
  assert.match(url, /^https:\/\/127\.0\.0\.1:\d+$/)
  assert.ok(origin === url && Number(port) > 1023 && !['7002', '8001'].includes(port))
  const { chromium } = createRequire(process.cwd() + '/package.json')('playwright')
  const browser = await chromium.launch({
    args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
  })
  const appearance = url + '/api/v2/appearance'
  let blocked = false
  async function open() {
    const ctx = await browser.newContext({ ignoreHTTPSErrors: true, serviceWorkers: 'block' })
    const device = { writes: [], drop: undefined, reloaded: 0 }
    await ctx.route('**/*', async (route) => {
      const r = route.request()
      if (new URL(r.url()).origin !== origin) {
        blocked = true
        return route.abort()
      }
      if (r.url() === appearance && r.method() === 'PUT') {
        device.writes.push(r.postDataJSON())
        const drop = device.drop
        if (drop) {
          device.drop = undefined
          const reply = await route.fetch({ maxRetries: 0, maxRedirects: 0 })
          assert.equal(reply.status(), 200)
          const saved = await reply.json()
          assert.equal(saved.revision, r.postDataJSON().revision + 1)
          if (drop === 'different') {
            console.log('supersede')
            assert.equal(await receive(), saved.revision + 1)
          }
          await reply.dispose()
          return route.abort('failed')
        }
      }
      return route.continue()
    })
    await ctx.routeWebSocket(
      (dest) => dest.href !== 'wss://' + host + '/api/v2/events',
      (socket) => {
        blocked = true
        return socket.close()
      },
    )
    const page = await ctx.newPage()
    page.setDefaultTimeout(9000)
    const response = (method) =>
      page.waitForResponse((r) => r.url() === appearance && r.request().method() === method)
    page.on('response', (r) => {
      if (r.url() === appearance && r.request().method() === 'GET') device.reloaded++
    })
    stage = 'login'
    const landing = await page.goto(url + '/login')
    assert.equal(
      createHash('sha256')
        .update(await landing.body())
        .digest('hex'),
      digest,
    )
    await page.fill('#login-name', 'admin')
    await page.fill('#login-password', password)
    await Promise.all([response('GET'), page.locator('button[type=submit]').click()])
    const row = page
      .locator('.thread-row')
      .filter({ hasText: popup ? 'Live fixture' : 'Plan fixture 0' })
      .first()
    stage = 'select thread'
    await row.click()
    const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
    const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
    const plan = page.getByRole('dialog', { name: '工作计划', exact: true })
    const editor = menu.locator('.session-menu-editor')
    async function settings() {
      const [r] = await Promise.all([response('GET'), button(page, '系统设置').click()])
      await panel.waitFor()
      assert.equal(r.status(), 200)
      return r.json()
    }
    async function save(action) {
      const [r] = await Promise.all([response('PUT'), action()])
      assert.equal(r.status(), 200)
      return r.json()
    }
    async function edit(name) {
      await button(page, '当前会话更多操作').click()
      await button(menu, name).click()
      await editor.waitFor()
    }
    async function viewPlan() {
      await button(page.locator('.chat-header'), '工作计划').click()
      await plan.getByLabel('计划阶段顺序').waitFor()
    }
    const tab = (name) => panel.getByRole('tab', { name, exact: true }).click()
    return Object.assign(device, {
      page,
      plan,
      viewPlan,
      menu,
      panel,
      editor,
      tab,
      settings,
      save,
      edit,
      response,
    })
  }
  try {
    const a = await open()
    if (popup) {
      const { page, panel } = a
      stage = 'global pending'
      const stack = page.locator('.interaction-window-stack')
      await stack.getByText('Which value?', { exact: true }).waitFor()
      stage = 'change to inline'
      await a.settings()
      await a.tab('交互')
      await panel.getByLabel('待处理交互', { exact: true }).selectOption('false')
      const view = await a.save(() => button(panel, '保存设置').click())
      assert.equal(view.settings.autoInteractionPopup, false)
      await button(panel, '关闭设置').click()
      stage = 'inline question'
      await stack.waitFor({ state: 'detached' })
      const inline = page.getByRole('group', { name: '待处理交互', exact: true })
      await inline.getByText('Which value?', { exact: true }).waitFor()
      await inline.getByLabel('Example：其他操作或答案').fill('fixture')
      const [reply] = await Promise.all([
        page.waitForResponse((r) => r.url().endsWith('/responses') && r.request().method() === 'POST'),
        button(inline, '提交答案').click(),
      ])
      assert.equal(reply.status(), 200)
      await inline.getByText('Which value?', { exact: true }).waitFor({ state: 'detached' })
      assert.equal(await stack.count(), 0)
      assert.equal(blocked, false)
      console.log('inline')
      return
    }
    const b = await open()
    const { page, panel, menu, editor, plan } = a
    await page.bringToFront()
    stage = 'appearance'
    await a.settings()
    await a.tab('外观')
    await panel.getByLabel('主题', { exact: true }).selectOption('light')
    await panel.getByLabel('正文宽度百分比').fill('68')
    await a.tab('状态')
    await panel.getByRole('checkbox', { name: '账户额度', exact: true }).uncheck()
    await button(panel, '上移连接状态').click()
    await a.tab('交互')
    await panel.getByRole('checkbox', { name: /完整渲染已加载消息/ }).check()
    await panel.getByRole('switch', { name: '跨设备同步阅读进度' }).uncheck()
    await panel.getByLabel('待处理交互', { exact: true }).selectOption('false')
    stage = 'offline mute'
    await panel.locator('summary').filter({ hasText: '管理勿扰会话' }).click()
    const offline = panel.locator('details .appearance-control').filter({ hasText: 'west' })
    await button(offline, '取消勿扰').click()
    const saved = await a.save(() => button(panel, '保存设置').click())
    assert.deepEqual(saved.settings.mutedSessions, [{ target: 'east', threadId: 'shared' }])
    assert.deepEqual(saved.settings.statusFields, ['connection', 'model'])
    assert.equal(saved.settings.renderAllMessages, true)
    assert.equal(saved.settings.syncReading, false)
    assert.equal(saved.settings.autoInteractionPopup, false)
    await button(panel, '关闭设置').click()
    stage = 'width'
    const transcript = page.locator('.chat .transcript')
    const gutters = await transcript.evaluate((view) => {
      const css = getComputedStyle(view)
      return [css.paddingLeft, css.paddingRight].map(
        (width) => parseFloat(width) / view.parentElement.clientWidth,
      )
    })
    assert.ok(gutters.every((fraction) => Math.abs(fraction - 0.16) < 0.002))
    await button(page, '窗口内全屏').click()
    await page.locator('.chat-fullscreen').first().waitFor()
    // Fullscreen uses symmetric scrollbar gutters and margins on the content.
    const width = await transcript.evaluate((el) => el.clientWidth)
    const replyBox = await transcript.locator('.message.agent .bubble').first().boundingBox()
    assert.ok(Math.abs(replyBox.width - width * 0.68) < 2)
    assert.ok(Math.abs(replyBox.x + replyBox.width / 2 - page.viewportSize().width / 2) < 1)
    await button(page, '退出全屏').click()
    stage = 'second device reload'
    await b.page.reload()
    await b.page.locator('html[data-theme=light]').waitFor()
    const other = await b.settings()
    assert.deepEqual(other, saved)
    await b.tab('交互')
    assert.equal(await b.panel.getByRole('checkbox', { name: /完整渲染已加载消息/ }).isChecked(), true)
    assert.equal(await b.panel.getByRole('switch', { name: '跨设备同步阅读进度' }).isChecked(), false)
    await button(b.panel, '关闭设置').click()
    stage = 'peer reorder'
    await a.edit('编辑常用操作')
    await button(editor, '添加永久删除').click()
    await b.edit('排序全部操作')
    await button(b.editor, '排序置顶会话').press('ArrowDown')
    const [order, refreshed] = await Promise.all([
      b.save(() => button(b.editor, '保存').click()),
      a.response('GET'),
    ])
    assert.deepEqual(order.settings.sessionMenuOrder.slice(0, 2), ['rename', 'pin'])
    assert.deepEqual(await refreshed.json(), order)
    await b.editor.waitFor({ state: 'hidden' })
    await button(b.menu, '关闭会话管理').click()
    stage = 'lost matching receipt'
    const lost = async (drop) => {
      const count = a.writes.length
      const reads = a.reloaded
      a.drop = drop
      await button(editor, '保存').click()
      if (drop === 'matching') await editor.waitFor({ state: 'hidden' })
      else await editor.getByRole('alert').waitFor()
      assert.equal(a.writes.length, count + 1)
      assert.equal(a.drop, undefined)
      assert.ok(a.reloaded > reads)
      return a.writes.at(-1)
    }
    const request = await lost('matching')
    assert.equal(request.revision, order.revision)
    assert.deepEqual(request.settings.mutedSessions, order.settings.mutedSessions)
    assert.deepEqual(request.settings.sessionMenuOrder, order.settings.sessionMenuOrder)
    assert.equal(request.settings.sessionMenuActions.at(-1), 'delete')
    stage = 'lost superseded receipt'
    await button(menu, '编辑常用操作').click()
    await button(editor, '添加查找消息').click()
    await lost('different')
    await button(editor, '移除查找消息').waitFor()
    await button(editor, '取消').click()
    await button(menu, '关闭会话管理').click()
    stage = 'plan'
    await a.viewPlan()
    const select = plan.getByLabel('计划阶段顺序')
    const rows = () => plan.locator('ol > li').evaluateAll((items) => items.map((e) => e.value))
    assert.equal(await select.inputValue(), 'reverse')
    assert.deepEqual(await rows(), [3, 2, 1])
    const choose = async (value, expected) => {
      const reply = await a.save(() => select.selectOption(value))
      assert.equal(reply.settings.planStageOrder, value)
      assert.deepEqual(await rows(), expected)
    }
    await choose('forward', [1, 2, 3])
    // Each step can have its own disclosure. Only the list owns the sort order.
    const list = plan.locator('.plan-steps > details')
    const heading = plan.locator('.plan-steps > details > summary')
    assert.equal(await list.count(), 1)
    assert.equal(await list.evaluate((element) => element.open), true)
    await heading.filter({ hasText: '全部阶段' }).click()
    assert.equal(await list.getAttribute('open'), null)
    await choose('unfinished', [2, 3, 1])
    assert.equal(await list.getAttribute('open'), null)
    await choose('reverse', [3, 2, 1])
    stage = 'last plan'
    console.log('rollover')
    assert.equal(await receive(), true)
    await heading.filter({ hasText: '上次阶段' }).waitFor()
    assert.equal(await list.count(), 1)
    assert.equal(await plan.locator('ol[aria-label="本轮阶段"]').count(), 0)
    assert.equal(await plan.locator('ol[aria-label="上次阶段"] > li').count(), 3)
    assert.deepEqual(await rows(), [3, 2, 1])
    await choose('forward', [1, 2, 3])
    await button(plan, '关闭工作计划').click()
    stage = 'reset settings'
    const latest = await b.settings()
    assert.equal(latest.settings.planStageOrder, 'forward')
    await button(b.panel, '恢复默认').click()
    const reset = await b.save(() => button(b.panel, '保存设置').click())
    assert.equal(reset.settings.planStageOrder, 'forward')
    assert.equal(reset.settings.syncReading, true)
    assert.equal(blocked, false)
    console.log('complete')
  } finally {
    await browser.close()
  }
}

try {
  await run()
} catch (error) {
  console.error(
    'Appearance stage',
    stage,
    error.name,
    error.stack?.match(/rust_appearance_browser.mjs:(\d+)/)?.[1],
  )
  process.exitCode = 1
} finally {
  await lines.return()
  process.stdin.unref()
}
