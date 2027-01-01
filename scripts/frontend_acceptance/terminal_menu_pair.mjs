import { api, button, check, narrow } from './registry_fixture.mjs'
import { attach, exact, manage, probe, signal, until } from './terminal_probe.mjs'
import { swipe } from '../../frontend/tests/workspace/touch.mjs'
import { allSessionActions, commonSessionActions } from '../../frontend/tests/session-inspection.mjs'

async function prepare(page) {
  if (narrow) {
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.addInitScript(() =>
      localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ chatSwipeLeft: 'menu' })),
    )
  }
}
async function open(ctx, menu) {
  if (narrow) {
    const head = ctx.page.locator('.chat-header')
    await swipe(head, 250, -155, 0, 'hold')
    const preview = ctx.page.locator('.session-layers .terminal-summary')
    await preview.waitFor()
    const hidden = await preview.evaluate(
      (node) =>
        !!node.closest('[inert]') &&
        !!node.closest('[aria-hidden=true]') &&
        node.innerText.includes('运行中'),
    )
    await preview.evaluate((node) => node.click())
    check(
      'W23-363',
      hidden &&
        !(await menu.count()) &&
        ctx.streams.length === 1 &&
        ctx.streams[0].sent.join() === 'open,inspect',
      '合成左滑预览显示原会话运行中摘要，预览层不可操作且隐藏于无障碍树，直接触发也没有新检查',
    )
    await head.evaluate((node) => {
      const end = new Event('touchend', { bubbles: true, cancelable: true })
      Object.defineProperties(end, {
        touches: { value: [] },
        changedTouches: { value: [{ identifier: 7, clientX: 95, clientY: 200 }] },
      })
      node.dispatchEvent(end)
    })
  } else await ctx.activate(button(ctx.page, '当前会话更多操作'))
  await menu.waitFor()
}
async function copyLock(ctx, menu, report) {
  const { page, activate } = ctx
  const actions = await allSessionActions(menu)
  check(
    'W23-362',
    !(await actions.locator('.terminal-summary').count()) &&
      (await commonSessionActions(menu).locator('.terminal-summary').count()) === 1 &&
      !(await menu.locator('[data-action].terminal-summary').count()) &&
      ctx.streams.length === 1,
    '展开全部操作后摘要仍只出现于常用操作区，不属于操作排序项',
  )
  const gate = Promise.withResolvers()
  const read = api + 'auth/session'
  await page.evaluate((id) => {
    navigator.clipboard.writeText = async (text) => {
      window.fixtureState.writes++
      window.fixtureState.matched = text === id
    }
  }, ctx.thread)
  await page.route(
    read,
    async (route) => {
      await gate.promise
      if (route.request().url() !== read || route.request().method() !== 'GET')
        throw Error('Unexpected fixture request')
      await route.continue()
    },
    { times: 1 },
  )
  let locked
  try {
    await Promise.all([page.waitForRequest(read), activate(button(actions, '复制会话 ID'))])
    await until(() => report.isDisabled())
    await report.evaluate((node) => node.click())
    locked = (await report.getAttribute('aria-busy')) === 'false' && ctx.streams.length === 1
  } finally {
    gate.resolve()
  }
  await exact(menu, '已复制会话 ID').waitFor()
  check(
    'W23-368',
    locked &&
      (await report.isEnabled()) &&
      ctx.streams.length === 1 &&
      (await page.evaluate(() => window.fixtureState.writes === 1 && window.fixtureState.matched)),
    '本地模拟复制会话标识，设备复核等待期间摘要禁用且没有误报检查中。复核后恢复可用，未另开连接',
  )
}
function scoped(stream, primary) {
  return (
    stream.scope &&
    stream.sent.join() === 'inspect' &&
    stream.closed &&
    !stream.frames &&
    !stream.slot &&
    stream.received.join() === 'inventory' &&
    stream.rows?.length === 1 &&
    stream.rows[0].instance === primary.actual &&
    stream.rows[0].state === 'idle'
  )
}
async function inspect(ctx, menu, report, stream) {
  const { activate, page } = ctx
  await report.focus()
  if (narrow) await activate(report)
  else await page.keyboard.press('Enter')
  await until(() => ctx.streams[1]?.sent[0] === 'inspect')
  check(
    'W23-029',
    (await report.isDisabled()) &&
      (await report.getAttribute('aria-busy')) === 'true' &&
      (await report.textContent()).includes('正在核对终端') &&
      /刷新终端状态，终端 ×1 · 运行中/.test(await report.getAttribute('aria-label')),
    '检查挂起时显示核对中，保留原摘要无障碍名称并禁用按钮',
  )
  await report.evaluate((node) => node.click())
  const one = ctx.streams.length === 2 && ctx.streams[1].sent.join() === 'inspect'
  await signal('inspect')
  await report.filter({ hasText: '终端 ×1 · 前台空闲' }).waitFor()
  await until(() => ctx.streams[1].closed)
  check(
    'W23-030',
    one &&
      ctx.streams.length === 2 &&
      ctx.streams[1].sent.join() === 'inspect' &&
      (await report.isEnabled()) &&
      (await report.getAttribute('aria-busy')) === 'false',
    '等待中再次触发禁用按钮，仍只存在一次检查，结果返回后允许下次操作',
  )
  check(
    narrow ? 'W23-364' : 'W23-365',
    scoped(ctx.streams[1], stream) && (await menu.isVisible()) && ctx.events === 1,
    narrow
      ? '完成合成左滑手势本身不核对。点击摘要后才建立原范围只读通道，收到同一槽位空闲状态后关闭'
      : 'Enter 激活当前会话摘要，一次有范围 inspect 收到原槽位空闲状态，不新开交互终端',
  )
  if (!narrow) {
    await report.focus()
    await page.keyboard.press('Space')
    await until(() => ctx.streams[2]?.closed)
    check(
      'W23-366',
      scoped(ctx.streams[2], stream) && ctx.streams.length === 3 && (await report.isEnabled()),
      'Space 单独激活同一摘要，收到同一实例的清单后关闭只读连接',
    )
  }
}
async function restricted(ctx, menu, report) {
  const { page, activate, header } = ctx
  const original = ctx.streams.length
  await activate(button(menu, '关闭会话管理'))
  const next = page.waitForResponse(
    async (r) =>
      r.url() === api + 'targets' &&
      (await r.json()).items.some((t) => t.id === ctx.target && t.terminalRestricted),
    { timeout: 25000 },
  )
  await signal('restricted')
  await next
  await page.waitForResponse(
    (r) => r.url().startsWith(api + 'targets/' + encodeURIComponent(ctx.target) + '/threads?') && r.ok(),
    { timeout: 21000 },
  )
  await activate(header)
  await exact(page, '此连接仅支持 Codex，无法打开 SSH 终端。').waitFor()
  await activate(button(page, '当前会话更多操作'))
  await report.waitFor()
  const eligible = (await report.isEnabled()) && (await report.textContent()).includes('终端 ×1')
  await activate(report)
  await page.waitForTimeout(200)
  check(
    'W23-369',
    eligible &&
      ctx.streams.length === original &&
      !(await ctx.panel.count()) &&
      (await report.isVisible()) &&
      (await report.getAttribute('aria-busy')) === 'false' &&
      !(await page.evaluate(() => window.fixtureState.invalid)),
    '受控投影仅收紧隔离目标的目录限制。真实目录重新读取后，点击旧摘要没有建立检查连接。常规受限目录不会返回已有槽位，未验证真实控制专用目标',
  )
}
async function run(ctx) {
  if (!ctx.enabled) return
  const { panel, page, activate } = ctx
  const stream = await attach(ctx)
  await manage(ctx, true)
  await panel.locator('.inventory summary').filter({ hasText: '前台空闲' }).waitFor()
  const refresh = button(panel, '刷新终端状态')
  await activate(refresh)
  await until(() => stream.sent.includes('inspect'))
  const pending = await refresh.isDisabled()
  await activate(button(panel, '收起终端'))
  await panel.waitFor({ state: 'hidden' })
  await signal('background')
  await until(() => stream.rows?.length === 1)
  const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
  await open(ctx, menu)
  const report = menu.locator('.terminal-summary')
  await report.filter({ hasText: '运行中' }).waitFor()
  check(
    'W23-358',
    pending &&
      stream.rows[0].state === 'active' &&
      stream.rows[0].instance === stream.actual &&
      ctx.streams.length === 1 &&
      !(await panel.count()) &&
      !stream.frames &&
      !stream.closed,
    '收起后原通道收到更晚的真实清单，菜单更新原槽位的运行中状态，原面板保持收起，未创建额外检查',
  )
  await copyLock(ctx, menu, report)
  await inspect(ctx, menu, report, stream)
  await restricted(ctx, menu, report)
}
await probe(run, prepare)
