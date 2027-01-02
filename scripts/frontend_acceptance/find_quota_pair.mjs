// Run only through find_quota_pair.py. Delay unmodified service responses
// so a late limit update arrives while the local search changes the viewport.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  mode,
  narrow,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

function lateQuota() {
  const parse = Response.prototype.json
  const gate = (window.quotaGate = {})
  Response.prototype.json = async function (...args) {
    const value = await parse.apply(this, args)
    if (this.url.endsWith('/limits') && !gate.begin) {
      if (!this.ok || this.headers.get('x-rc-stub') === 'true') {
        gate.unsupported = true
        return value
      }
      await new Promise((resolve) => {
        gate.begin = resolve
      })
      gate.pending = true
    } else if (this.url.endsWith('/pending') && gate.pending && !gate.release) {
      await new Promise((resolve) => {
        gate.release = resolve
      })
    }
    return value
  }
}
function observeSearch() {
  const reader = document.querySelector('.transcript')
  const strip = document.querySelector('.status-strip')
  const gate = window.quotaGate
  const sample = () => [strip.clientHeight, reader.clientHeight, !!strip.querySelector('.quota-control')]
  gate.samples = [sample()]
  const observer = new ResizeObserver(() => {
    if (!document.querySelector('.message-search-controls')) return
    observer.disconnect()
    gate.samples.push(sample())
    gate.release()
    requestAnimationFrame(() => gate.samples.push(sample()))
  })
  observer.observe(reader)
}

const { select, permit } = readerAccess()
async function run(page, writes, activate) {
  await page.addInitScript(lateQuota)
  const first = page.waitForResponse(api + 'targets')
  const limit = page.waitForResponse((reply) => reply.url().endsWith('/limits'))
  await page.goto(origin)
  const { deviceId } = await login(page, 'admin', password, activate)
  const target = (await (await first).json()).items[0]
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const path = select(base, await row.getAttribute('data-thread-id'))
  await activate(row)
  await page.locator('.transcript').getByText('alpha paired message', { exact: true }).waitFor()
  await activate(button(page, '当前会话更多操作'))
  const actions = page.getByRole('region', { name: '全部操作', exact: true })
  await actions.locator('button.menu-action').first().waitFor()
  const expand = button(actions, '展开全部操作')
  if (await expand.isVisible()) await activate(expand)
  await page.waitForFunction(() => !!window.quotaGate.begin || window.quotaGate.unsupported)
  const quota = await limit
  assert.ok(
    quota.url() === base + '/limits' && (await quota.request().headerValue('x-rc-device')) === deviceId,
  )
  const unsupported = await page.evaluate(() => window.quotaGate.unsupported)
  assert.ok(quota.ok() && (quota.headers()['x-rc-stub'] === 'true') === !!unsupported)
  const id = narrow ? 'W12-278' : 'W12-001'
  const input = page.getByLabel('查找已加载消息', { exact: true })
  const focused = (el) => el.evaluate((node) => document.activeElement === node)
  const match = async () => {
    assert.ok((await focused(input)) && !(await actions.count()))
    await input.fill('paired')
    await page
      .locator('.message-search-controls')
      .getByText(/^(共 1 条|1 \/ 1)$/)
      .waitFor()
    assert.ok(await focused(input))
  }
  if (unsupported) {
    assert.equal(mode, 'rust')
    await activate(button(actions, '查找消息'))
    await input.waitFor()
    await match()
    await activate(button(page, '关闭消息查找'))
    await input.waitFor({ state: 'detached' })
    check(
      id + '.quota-blocked',
      (await focused(button(page, '当前会话更多操作'))) &&
        !(await page.locator('.quota-control').count()) &&
        !writes.includes(path + '/history-search'),
      '实际额度读取为占位。查找获得焦点并本地匹配一项，关闭后焦点回到标题栏。不显示虚假用量，不能测量额度迟到的换行。',
    )
    return
  }
  const read = page.waitForResponse(base + '/pending')
  await page.evaluate(() => window.quotaGate.begin())
  await page.waitForFunction(() => !!window.quotaGate.release)
  const pending = await read
  assert.ok(pending.ok() && (await pending.request().headerValue('x-rc-device')) === deviceId)
  await page.evaluate(observeSearch)
  await activate(button(actions, '查找消息'))
  await input.waitFor()
  await page.locator('.status-strip .quota-control').waitFor()
  if (narrow) await button(page, '展开会话状态').waitFor()
  await page.waitForFunction(() => window.quotaGate.samples.length === 3)
  const [before, opened, paint] = await page.evaluate(() => window.quotaGate.samples)
  assert.ok((await focused(input)) && !(await actions.count()))
  assert.ok(
    (await page.locator('.transcript').getByText('alpha paired message', { exact: true }).count()) === 1,
  )
  await match()
  if (narrow) {
    await activate(button(page, '展开会话状态'))
    await page.locator('.status-strip .status-row-secondary').waitFor()
    await activate(button(page, '收起会话状态'))
    await page.locator('.status-strip .status-row-secondary').waitFor({ state: 'hidden' })
    assert.equal(await input.inputValue(), 'paired')
  }
  await activate(button(page, '关闭消息查找'))
  await input.waitFor({ state: 'detached' })
  check(
    id + '.late-quota',
    (await focused(button(page, '当前会话更多操作'))) &&
      before[0] > 0 &&
      opened[1] < before[1] &&
      !before[2] &&
      !opened[2] &&
      paint[2] &&
      !writes.includes(path + '/history-search') &&
      writes.every((url) => url === auth + 'login' || url.startsWith(base + '/')),
    '按下查找时交付真实额度关联的待办复核。菜单关闭，焦点交给查找框，聊天保留，本地匹配一项，未搜索历史，关闭后焦点回到标题栏。状态栏及正文高度 ' +
      opened.slice(0, 2).join('/') +
      ' → ' +
      paint.slice(0, 2).join('/'),
  )
  check(
    'FE10.quota.layout',
    paint[0] === opened[0] && paint[1] === opened[1],
    '额度按钮出现前后状态栏不临时换行，正文区域只随查找栏收缩。',
  )
}
await pair(() => fixture(narrow, run, permit))
