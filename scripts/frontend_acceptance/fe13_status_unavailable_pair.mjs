// Keep the historical probe intact. Here the failed catalog must have
// reached the workbench before observing the selected session's strip.
import assert from 'node:assert/strict'
import { mode, narrow, button, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit } from './status_controls_pair.mjs'

const s = {}
const text = (parent, label) => parent.getByText(label, { exact: true })

async function run(page, writes, activate) {
  assert.equal(mode, 'python')
  const initial = page.waitForResponse((r) => r.ok() && r.url().endsWith('/control'))
  await attach(s, page, writes, activate)
  const control = await (await initial).json()
  assert.equal(control.thread.id, s.id)
  assert.equal(control.epoch, s.epoch)
  const { strip, model, fold, base } = s
  const showConnection = async (label) => {
    const connection = text(strip, label)
    await connection.waitFor({ state: 'attached' })
    await model.waitFor()
    // The strip measures row widths on the next frame. The shorter
    // placeholder may remove the fold button altogether on a phone.
    const collapsed = await strip.evaluate(async (el) => {
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      return !!el.querySelector('.status-fold[aria-expanded="false"]')
    })
    if (collapsed) await activate(fold)
    await connection.waitFor()
  }
  const row = page.locator('.thread-entry').filter({ has: text(page, 'alpha current') })
  const response = (search) =>
    page.waitForResponse(
      (r) => r.url().startsWith(base + '/threads?') && new URL(r.url()).searchParams.get('search') === search,
    )
  await showConnection('已连接')
  const element = await strip.elementHandle()
  const displayed = await model.getAttribute('aria-label')
  assert.ok(displayed && displayed !== '模型与权限：模型未知')
  await activate(button(page, narrow ? '返回会话列表' : '搜索会话'))
  const input = page.getByRole('textbox', { name: '搜索会话', exact: true })
  const failure = response('alpha')
  await input.fill('alpha')
  if (narrow) await activate(row)
  const failed = await failure
  assert.equal(failed.status(), 503)
  assert.ok(!failed.headers()['x-rc-stub'])
  assert.equal((await failed.json()).code, 'TARGET_READ_UNAVAILABLE')
  // The list is hidden in portrait chat. Its target-specific error still
  // marks the commit of the failed read in the same Vue render.
  const unavailable = page.locator('.thread-list > p').filter({ hasText: '会话暂不可用' })
  await unavailable.waitFor({ state: 'attached' })
  await showConnection('连接不可用')
  check(
    'W20-010',
    (await element.evaluate((el) => el.isConnected)) &&
      (await model.isVisible()) &&
      (await model.isDisabled()) &&
      (await model.getAttribute('aria-label')) === '模型与权限：模型未知' &&
      !(await text(strip, '已连接').count()) &&
      !(await strip.locator('.permission-control:enabled,.quota-control').count()) &&
      !(await row.count()) &&
      !(await page.locator('.attach-button:enabled,button.send:enabled').count()) &&
      !s.writesOnly().length,
    '目标搜索目录 503 已应用，原状态栏显示不可用，模型只读且不沿用旧值，无额度、设置和发送权限',
  )
  if (narrow) await activate(button(page, '返回会话列表'))
  const [ready] = await Promise.all([response(''), input.fill('')])
  assert.ok(ready.ok())
  const catalog = await ready.json()
  await row.waitFor()
  if (narrow) await activate(row)
  await button(strip, displayed).waitFor()
  await s.quota.waitFor()
  await showConnection('已连接')
  check(
    'FE13.status.recovered',
    catalog.epoch === s.epoch &&
      catalog.threads.some((thread) => thread.id === s.id) &&
      !(await unavailable.count()) &&
      !(await text(strip, '连接不可用').count()) &&
      !s.writesOnly().length,
    '清空搜索后，同代次目录重新包含当前行并恢复已连接与原模型显示，未写入设置或发消息',
  )
}

await pair(() => fixture(narrow, run, (req) => permit(s, req)))
