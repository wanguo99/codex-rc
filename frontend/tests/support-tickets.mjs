// Synthetic browser acceptance for requester and administrator workflows.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { preview } from 'vite'
import { launchFixtureBrowser, engine } from './fixture-browser.mjs'

const server = await preview({
  root: fileURLToPath(new URL('../', import.meta.url)),
  configFile: false,
  preview: { host: '127.0.0.1', port: 0 },
  logLevel: 'silent',
})
let browser
try {
  browser = await launchFixtureBrowser()
  const origin = 'http://127.0.0.1:' + server.httpServer.address().port
  const records = []
  const events = new Map()
  const now = 1700000000
  let lastRevision
  async function client(name, admin, mobile = false) {
    const context = await browser.newContext({
      serviceWorkers: 'block',
      colorScheme: admin ? 'dark' : 'light',
      ...(mobile
        ? {
            viewport: { width: 320, height: 720 },
            ...(engine === 'firefox' ? {} : { isMobile: true, hasTouch: true }),
          }
        : {}),
    })
    // A legacy, unversioned light setting migrates to Smart Alarm dark;
    // a newly chosen alternate light setting continues to be honored.
    await context.addInitScript(
      ({ admin }) => {
        localStorage.setItem(
          'codex-rc.appearance.v1',
          JSON.stringify({
            theme: 'light',
            ...(admin ? {} : { themePaletteVersion: 2 }),
          }),
        )
      },
      { admin },
    )
    const device = name + '-device'
    await context.route('**/api/**', async (route) => {
      const req = route.request()
      const url = new URL(req.url())
      const path = url.pathname.replace(/^\/api\/v2\/tabs\/[a-f0-9]{32}\//, '/api/v2/')
      if (path === '/api/v2/deployment') return route.fulfill({ json: { mode: 'central', apiVersion: 2 } })
      if (url.searchParams.get('capabilities') === 'tab-sessions')
        return route.fulfill({ json: { authenticated: false, tabSessions: true } })
      const suffix = path.slice('/api/v2/'.length)
      if (suffix === 'auth/session')
        return route.fulfill({
          json: {
            authenticated: true,
            supportTickets: true,
            deviceId: device,
            user: { id: name, username: name, platformRole: admin ? 'admin' : 'user' },
            workspace: { id: name + '-workspace', label: name },
          },
        })
      assert.equal(req.headers()['x-rc-device'], device)
      if (suffix === 'targets') return route.fulfill({ json: { items: [] } })
      if (suffix === 'prompts') return route.fulfill({ json: { revision: 0, items: [] } })
      if (!suffix.startsWith('support/tickets')) return route.fulfill({ status: 404, json: {} })
      if (suffix === 'support/tickets') {
        if (req.method() === 'GET') {
          const all = url.searchParams.get('scope') === 'all'
          assert.ok(!all || admin)
          const status = url.searchParams.get('status')
          const priority = url.searchParams.get('priority')
          const assigned = url.searchParams.get('assigned')
          return route.fulfill({
            json: {
              items: records.filter(
                (row) =>
                  (all || row.requester === name) &&
                  (!status || row.status === status) &&
                  (!priority || row.priority === priority) &&
                  (!assigned || (assigned === 'me' ? row.handler === name : row.handler === null)),
              ),
              hasMore: false,
            },
          })
        }
        const body = req.postDataJSON()
        assert.match(body.requestId, /^[a-f0-9-]{32,36}$/)
        const ticket = {
          id: 'synthetic-ticket-' + (records.length + 1),
          number: records.length + 1,
          title: body.title,
          description: body.description,
          category: body.category,
          priority: body.priority,
          requester: name,
          handler: null,
          status: 'open',
          revision: 1,
          createdAt: now,
          updatedAt: now,
        }
        records.push(ticket)
        events.set(ticket.id, [])
        return route.fulfill({ status: 201, json: ticket })
      }
      const [, , id, action] = suffix.split('/')
      const ticket = records.find((row) => row.id === id)
      assert.ok(ticket && (admin || ticket.requester === name))
      if (!action) return route.fulfill({ json: ticket })
      if (action === 'history') return route.fulfill({ json: { items: events.get(id), hasMore: false } })
      const body = req.postDataJSON()
      assert.equal(body.side, admin && ticket.requester !== name ? 'support' : 'requester')
      assert.equal(body.revision, ticket.revision)
      lastRevision = body.revision
      ticket.revision++
      ticket.updatedAt = now + ticket.revision
      if (body.action === 'claim') {
        ticket.handler = name
        ticket.status = 'in_progress'
      } else if (body.action === 'resolve') ticket.status = 'resolved'
      else if (body.action === 'close') ticket.status = 'closed'
      else if (body.action === 'reopen') {
        ticket.status = 'open'
        ticket.handler = null
      }
      events.get(id).push({
        revision: ticket.revision,
        author: name,
        side: body.side,
        kind: body.action ?? 'reply',
        body: body.body ?? null,
        createdAt: now + ticket.revision,
      })
      return route.fulfill({ json: ticket })
    })
    await context.routeWebSocket('**/events', (ws) =>
      ws.send(JSON.stringify({ schemaVersion: 2, type: 'targets.changed', targets: {} })),
    )
    const page = await context.newPage()
    await page.goto(origin)
    await page.getByText('暂无连接可用，请前往连接管理配置。', { exact: true }).waitFor()
    if (mobile) await page.getByRole('button', { name: '展开导航侧栏' }).click()
    const rail = mobile
      ? page.getByRole('dialog', { name: '导航侧栏' })
      : page.getByRole('complementary', { name: '工作台工具' })
    assert.deepEqual(
      await rail
        .getByRole('navigation', { name: '会话导航' })
        .getByRole('button')
        .evaluateAll((buttons) => buttons.map((button) => button.getAttribute('aria-label'))),
      ['会话列表', '连接管理', ...(admin ? ['用户管理'] : []), '工单系统', '使用教程', '系统设置'],
    )
    assert.equal(await rail.locator('button.rail-head').count(), 0)
    assert.equal(await rail.locator('.rail-footer button.rail-toggle').count(), 1)
    const repositoryLink = rail.getByRole('link', { name: 'GitHub 仓库（新标签页）' })
    assert.equal(await repositoryLink.getAttribute('href'), 'https://github.com/wanguo99/codex-rc')
    assert.equal(await repositoryLink.getAttribute('target'), '_blank')
    assert.equal(await repositoryLink.getAttribute('rel'), 'noopener noreferrer')
    assert.ok(await repositoryLink.isVisible())
    const githubPath = await repositoryLink.locator('svg path').first().getAttribute('d')
    assert.ok(await repositoryLink.evaluate((link) => link.closest('.rail-footer') !== null))
    if (!mobile) {
      await page.mouse.move(500, 250)
      await repositoryLink.getByText('GitHub 仓库', { exact: true }).waitFor({ state: 'detached' })
      await rail.getByRole('button', { name: '固定侧栏', exact: true }).click()
      await repositoryLink.getByText('GitHub 仓库', { exact: true }).waitFor()
      await rail.getByRole('button', { name: '取消固定', exact: true }).click()
    } else {
      await repositoryLink.getByText('GitHub 仓库', { exact: true }).waitFor()
      await context.route('https://github.com/wanguo99/codex-rc', (route) =>
        route.fulfill({
          contentType: 'text/html',
          body: '<title>Fixture Repository</title><h1>Fixture Repository</h1>',
        }),
      )
      const opened = context.waitForEvent('page')
      await repositoryLink.click()
      const repository = await opened
      await repository.getByRole('heading', { name: 'Fixture Repository' }).waitFor()
      assert.equal(new URL(repository.url()).pathname, '/wanguo99/codex-rc')
      assert.equal(await repository.evaluate(() => window.opener), null)
      await repository.close()
    }

    await page.getByRole('button', { name: '工单系统', exact: true }).click()
    const panel = page.getByRole('dialog', { name: '工单中心' })
    await panel.waitFor()
    await panel.getByRole('tab', { name: '我的工单' }).waitFor()
    assert.equal(await page.locator('html').getAttribute('data-theme'), admin ? 'dark' : 'light')
    const issueLink = panel.getByRole('link', { name: 'GitHub 提 Issue（新标签页）' })
    assert.equal(
      await issueLink.getAttribute('href'),
      'https://github.com/wanguo99/codex-rc/issues/new/choose',
    )
    assert.equal(await issueLink.getAttribute('target'), '_blank')
    assert.equal(await issueLink.getAttribute('rel'), 'noopener noreferrer')
    assert.ok(await issueLink.isVisible())
    assert.equal(await issueLink.locator('svg').count(), 2)
    assert.equal(await issueLink.locator('svg path').first().getAttribute('d'), githubPath)
    assert.equal(await issueLink.evaluate((link) => link.firstElementChild?.tagName.toLowerCase()), 'svg')
    // Exercise the real navigation contract without contacting GitHub or filing an issue.
    if (!admin) {
      await context.route('https://github.com/wanguo99/codex-rc/issues/new/choose', (route) =>
        route.fulfill({
          contentType: 'text/html',
          body: '<title>Fixture Issue</title><h1>Fixture Issue</h1>',
        }),
      )
      const opened = context.waitForEvent('page')
      await issueLink.click()
      const issue = await opened
      await issue.getByRole('heading', { name: 'Fixture Issue' }).waitFor()
      assert.equal(new URL(issue.url()).pathname, '/wanguo99/codex-rc/issues/new/choose')
      assert.equal(await issue.evaluate(() => window.opener), null)
      await issue.close()
    }

    return { context, page, panel }
  }
  const user = await client('fixture-user', false, true)
  assert.equal(await user.panel.getByRole('tab', { name: '工单处理' }).count(), 0)
  await user.panel.getByRole('tab', { name: '提交工单' }).click()
  await user.panel.getByLabel('工单标题').fill('Fixture connection issue')
  await user.panel.getByLabel('问题分类').selectOption('connection')
  await user.panel.getByLabel('优先级').selectOption('high')
  await user.panel.getByLabel('问题描述').fill('Synthetic issue only')
  await user.panel.getByRole('button', { name: '提交工单' }).click()
  await user.panel.getByRole('heading', { name: 'Fixture connection issue' }).waitFor()
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await user.page.screenshot({
      path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-support-light-mobile.png',
    })
  assert.equal(await user.panel.getByRole('button', { name: '受理工单' }).count(), 0)
  assert.ok(await user.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
  await user.panel.getByLabel('补充说明').fill('Fixture additional details')
  await user.panel.getByRole('button', { name: '发送回复' }).click()
  await user.panel.getByText('Fixture additional details', { exact: true }).waitFor()

  const admin = await client('fixture-admin', true)
  await admin.panel.getByRole('tab', { name: '工单处理' }).click()
  await admin.panel.getByLabel('处理人').selectOption('unassigned')
  await admin.panel.getByLabel('优先级').selectOption('high')
  await admin.panel.getByRole('button', { name: /Fixture connection issue/ }).click()
  await admin.panel.getByRole('button', { name: '受理工单' }).click()
  await admin.panel.getByText('处理中', { exact: true }).waitFor()
  await admin.panel.getByLabel('处理回复').fill('Fixture solution')
  await admin.panel.getByRole('button', { name: '发送回复' }).click()
  await admin.panel.getByText('Fixture solution', { exact: true }).waitFor()
  await admin.panel.getByRole('button', { name: '标记已解决' }).click()
  await admin.panel.getByText('已解决', { exact: true }).waitFor()
  if (process.env.CODEX_RC_SCREENSHOT_DIR)
    await admin.page.screenshot({ path: process.env.CODEX_RC_SCREENSHOT_DIR + '/fixture-support-dark.png' })
  assert.equal(lastRevision, 4)

  await user.panel.getByRole('button', { name: '刷新' }).click()
  await user.panel.getByText('Fixture solution', { exact: true }).waitFor()
  await user.panel.getByText('已解决', { exact: true }).waitFor()
  await user.panel.getByRole('button', { name: '关闭工单', exact: true }).click()
  await user.panel.getByText('已关闭', { exact: true }).waitFor()
  await user.panel.getByRole('button', { name: '重新打开', exact: true }).click()
  await user.panel.getByText('待受理', { exact: true }).waitFor()

  // Admins can submit their own requests using the same form.
  await admin.panel.getByRole('tab', { name: '提交工单' }).click()
  await admin.panel.getByLabel('工单标题').fill('Fixture admin request')
  await admin.panel.getByLabel('问题描述').fill('Synthetic admin description')
  await admin.panel.getByRole('button', { name: '提交工单' }).click()
  await admin.panel.getByRole('heading', { name: 'Fixture admin request' }).waitFor()
  await admin.panel.getByRole('button', { name: '返回列表' }).click()
  await admin.panel.getByRole('button', { name: /Fixture admin request/ }).waitFor()
  assert.equal(await admin.panel.getByRole('button', { name: /Fixture connection issue/ }).count(), 0)
  await user.panel.getByRole('button', { name: '返回列表' }).click()
  await user.panel.getByRole('button', { name: '刷新' }).click()
  assert.equal(await user.panel.getByRole('button', { name: /Fixture admin request/ }).count(), 0)
  await user.context.close()
  await admin.context.close()
  console.log(
    'PASS support requester, administrator, replies, state transitions, private lists and 320px layout: ' +
      engine,
  )
} finally {
  await browser?.close()
  await server.close()
}
