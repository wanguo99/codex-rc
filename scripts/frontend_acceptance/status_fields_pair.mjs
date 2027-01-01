import assert from 'node:assert/strict'
import { api, button, mode, narrow, fixture, pair, check } from './registry_fixture.mjs'
import { attach, permit } from './status_controls_pair.mjs'

const s = {}
const labels = {
  model: '模型',
  effort: '推理强度',
  git: 'Git 分支',
  context: '上下文',
  quota: '账户额度',
  connection: '连接状态',
  permission: '权限',
  resetTime: '重置时间',
  resetCountdown: '重置倒计时',
}
const appearance = api + 'appearance'
let revision = 0
let previous = Object.keys(labels)
let expected
let original
function allow(req) {
  if (permit(s, req)) return true
  if (!expected || req.url() !== appearance || req.method() !== 'PUT') return false
  const data = req.postDataJSON()
  try {
    assert.deepEqual(Object.keys(data).sort(), ['revision', 'settings'])
    assert.equal(data.revision, revision)
    const { statusFields, ...other } = data.settings
    assert.deepEqual(statusFields, expected)
    original ??= other
    assert.deepEqual(other, original)
  } catch {
    return false
  }
  expected = undefined
  return true
}
const exact = (root, name) => root.getByText(name, { exact: true })
const settle = () =>
  s.page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))))
async function save(fields) {
  const { page, activate } = s
  if (narrow) {
    await activate(button(page, '返回会话列表'))
    await activate(button(page, '展开导航侧栏'))
  }
  const [read] = await Promise.all([
    page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'GET'),
    activate(button(page, '系统设置')),
  ])
  const current = await read.json()
  assert.ok(read.ok() && current.revision === revision)
  if (revision) assert.deepEqual(current.settings.statusFields, previous)
  const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
  await activate(panel.getByRole('tab', { name: '状态', exact: true }))
  const option = (key) => panel.getByRole('checkbox', { name: labels[key], exact: true })
  for (const k of previous) {
    assert.ok(await option(k).isChecked())
    await activate(option(k))
  }
  for (const k of fields) {
    assert.ok(!(await option(k).isChecked()))
    await activate(option(k))
  }
  expected = fields
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url() === appearance && r.request().method() === 'PUT'),
    activate(button(panel, '保存设置')),
  ])
  assert.equal(expected, undefined)
  if (mode === 'rust') {
    assert.equal(response.status(), 422)
    await panel.getByRole('alert').filter({ hasText: '个人设置未确认保存' }).waitFor()
    assert.equal(await exact(panel, '已保存').count(), 0)
  } else {
    assert.ok(response.ok())
    const saved = await response.json()
    assert.equal(saved.revision, ++revision)
    assert.deepEqual(saved.settings.statusFields, fields)
    previous = fields
    await exact(panel, '已保存').waitFor()
  }
  await activate(button(panel, '关闭设置'))
  await panel.waitFor({ state: 'detached' })
  if (narrow) await activate(page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') }))
  await exact(page.locator('.transcript'), 'alpha paired message').waitFor()
  await settle()
}
const rows = (row) =>
  row.locator('.status-control').evaluateAll((nodes) => nodes.map((el) => el.textContent.trim()))
async function fieldOrder() {
  const { page, primary, secondary, strip, fold, activate } = s
  const [short, long] = s.usage.items[0].windows
  assert.ok(
    short.durationMinutes === 300 && long.durationMinutes === 10080 && short.resetsAt === long.resetsAt,
  )
  const local = await page.evaluate((seconds) => {
    const date = new Date(seconds * 1000)
    const pad = (x) => String(x).padStart(2, '0')
    const time = pad(date.getHours()) + ':' + pad(date.getMinutes())
    const stamp =
      pad(date.getMonth() + 1) +
      '/' +
      pad(date.getDate()) +
      ' (周' +
      '日一二三四五六'[date.getDay()] +
      ') ' +
      time
    return { time, stamp, today: date.toDateString() === new Date().toDateString() }
  }, short.resetsAt)
  assert.ok(local.today)
  const time = '重置 5h ' + local.time + ' · 7d ' + local.stamp
  const left = '重置 5h 待更新 · 7d 待更新'
  const reset = secondary.locator('.quota-reset-control')
  await save(['resetTime'])
  await reset.waitFor()
  const parts = await reset.locator('.reset-window').allTextContents()
  check('W20-084', parts[0] === '重置 5h ' + local.time, '按真实浏览器时区核对当日五小时窗口，省略日期')
  check('W20-085', parts[1] === ' · 7d ' + local.stamp, '相同日期和时刻的七日窗口仍保留月日及星期')
  check(
    'W20-075',
    (await reset.textContent()) === time &&
      !(await fold.count()) &&
      !(await primary.locator('.status-control').count()),
    '用户只选重置时间，次行只列两窗的日期与时刻，未出现倒计时或空主行折叠',
  )
  await save(['resetCountdown'])
  check(
    'W20-076',
    (await reset.count()) === 1 &&
      (await reset.textContent()) === left &&
      (await rows(secondary)).length === 1,
    '用户只选倒计时，无日期或时刻正文',
  )
  check(
    'W20-093',
    short.resetsAt * 1000 <= (await page.evaluate(() => Date.now())) &&
      (await reset.locator('.reset-window').allTextContents()).every((t) => t.endsWith('待更新')),
    '两窗均已到期，不显示负值或过期倒计时',
  )
  await save(['resetCountdown', 'resetTime'])
  check(
    'W20-078',
    (await reset.count()) === 2 && (await rows(secondary)).join('|') === left + '|' + time,
    '先倒计时再重置时间，保留两项和用户顺序',
  )
  await save(['effort', 'resetTime', 'model', 'context', 'quota', 'resetCountdown'])
  if (await fold.count()) await activate(fold)
  await secondary.waitFor()
  check(
    'W20-079',
    (await reset.count()) === 2 && (await rows(secondary)).join('|') === time + '|上下文 —|' + left,
    '次行重置时间与倒计时被上下文隔开，均独立显示',
  )
  check(
    'W20-002',
    (await rows(primary)).join('|') === 'low ▾|demo ▾|额度 75% · 60% ▾' &&
      (await rows(secondary)).join('|') === time + '|上下文 —|' + left &&
      revision === 5 &&
      (await strip.isVisible()),
    '交错保存六个字段后，主次两行各自保留相对次序',
  )
}
// Observe the temporary height and measurement flags without changing layout.
function observeMeasurements() {
  const marks = (window.statusMeasureMarks = [])
  const observer = new MutationObserver((records) => {
    for (const r of records)
      if (r.target.classList.contains('session-status-bar')) marks.push([r.attributeName, r.oldValue])
    if (marks.length >= 32) observer.disconnect()
  })
  observer.observe(document, {
    attributes: true,
    attributeFilter: ['style', 'data-measuring'],
    attributeOldValue: true,
    subtree: true,
  })
}
async function naturalWidth() {
  const { strip, fold, activate, secondary } = s
  await fold.waitFor()
  assert.ok(await secondary.isHidden())
  await activate(fold)
  await secondary.waitFor()
  await settle()
  const layout = await strip.evaluate((el) => {
    const style = getComputedStyle(el)
    const width = el.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)
    const widths = [...el.querySelectorAll('.status-row')].map((row) => {
      const children = [...row.querySelectorAll('.status-control')]
      return (
        children.reduce((n, c) => n + c.scrollWidth, 0) +
        (children.length - 1) * parseFloat(getComputedStyle(row).columnGap)
      )
    })
    const marks = window.statusMeasureMarks
    const temporary = marks.some(
      ([name, value], i) =>
        name === 'data-measuring' &&
        value === null &&
        marks[i + 1]?.[0] === 'data-measuring' &&
        marks[i + 1]?.[1] === '' &&
        marks[i + 2]?.[0] === 'style' &&
        /height:\s*[0-9.]+px/.test(marks[i + 2][1]),
    )
    return {
      width,
      widths,
      gap: parseFloat(style.columnGap),
      temporary,
      restored: !el.style.height && !el.hasAttribute('data-measuring'),
    }
  })
  const [first, second] = layout.widths
  check(
    'W20-015',
    layout.temporary &&
      layout.restored &&
      first > 0 &&
      second > 0 &&
      first + second + layout.gap > layout.width &&
      (await fold.isVisible()),
    '首次折叠时记录临时固定高度和测量标记的恢复，展开后逐项核对包含溢出内容、间距和两侧留白的宽度',
  )
  await activate(fold)
}
async function narrowLabels() {
  const { strip, fold, activate } = s
  await fold.waitFor()
  await activate(fold)
  await settle()
  const data = await strip.evaluate((el) => {
    const bar = getComputedStyle(el)
    const style = (name) => getComputedStyle(el.querySelector(name))
    const git = el.querySelector('.status-row-secondary [title^="fixture/"]')
    const branch = getComputedStyle(git)
    const reset = style('.quota-reset-control')
    return [
      bar.columnGap,
      bar.rowGap,
      bar.paddingLeft,
      bar.paddingBottom,
      style('.status-row-primary').columnGap,
      style('.model-control').flexShrink,
      branch.textOverflow,
      branch.whiteSpace,
      git.scrollWidth,
      git.clientWidth,
      reset.whiteSpace,
      reset.overflowWrap,
    ]
  })
  const [gap, rowGap, edge, bottom, primary, shrink, overflow, wrapping, full, cut, reset, wrap] = data
  check(
    'W20-029',
    gap === '6px' &&
      rowGap === '0px' &&
      edge === '4px' &&
      parseFloat(bottom) >= 1 &&
      primary === '3px' &&
      shrink === '2' &&
      overflow === 'ellipsis' &&
      wrapping === 'nowrap' &&
      full > cut &&
      reset === 'normal' &&
      wrap === 'anywhere',
    '390 像素模拟手机无额外底部安全区，核对紧凑间距、底部留白、模型可收缩、长分支省略与重置可换行',
  )
}
async function resize() {
  const { page, strip, primary, secondary, fold, activate } = s
  const fields = ['model', 'effort', 'quota', 'permission', 'context', 'connection']
  await save(fields)
  const el = await strip.elementHandle()
  const original = page.viewportSize()
  const same = () =>
    el.evaluate((node) => node.isConnected && !node.hasAttribute('data-measuring') && !node.style.height)
  const showSingle = async () =>
    (await same()) &&
    !(await fold.count()) &&
    (await secondary.isVisible()) &&
    Math.abs((await primary.boundingBox()).y - (await secondary.boundingBox()).y) < 1
  const collapsed = async () =>
    (await same()) &&
    (await fold.isVisible()) &&
    (await fold.getAttribute('aria-expanded')) === 'false' &&
    (await secondary.isHidden())
  const view = async (size) => {
    await page.setViewportSize(size)
    await settle()
    await settle()
  }
  if (narrow) {
    if ((await fold.getAttribute('aria-expanded')) === 'true') await activate(fold)
    assert.ok(await collapsed())
    await activate(fold)
    await secondary.waitFor()
    await view({ width: 738, height: 390 })
    assert.ok(await showSingle())
    await view(original)
    check(
      'W20-017',
      await collapsed(),
      '390×844 展开次行后改为 738×390 横屏并合为一行，恢复竖屏后同一组件重新收起',
    )
  } else {
    assert.ok(await showSingle())
    const compact = { width: 770, height: 840 }
    await view(compact)
    assert.ok(await collapsed())
    await activate(fold)
    await secondary.waitFor()
    await view(original)
    assert.ok(await showSingle())
    await view(compact)
    const reset = await collapsed()
    await view(original)
    check(
      'W20-016',
      reset && (await showSingle()),
      '桌面仅改变可用宽度，1360→770 展开后再宽窄切换，同一组件从展开复位到收起，恢复单行',
    )
    await save([...fields, 'git'])
    check(
      'W20-018',
      (await collapsed()) && (await secondary.locator('[title^="fixture/"]').count()) === 1,
      '桌面宽度不变，追加长 Git 分支导致重新折叠，状态栏未重挂',
    )
  }
}

async function run(page, writes, activate) {
  if (mode === 'python') await page.addInitScript(observeMeasurements)
  await attach(s, page, writes, activate)
  if (mode === 'python') await naturalWidth()
  if (mode === 'python' && narrow) await narrowLabels()
  await save([])
  if (mode === 'rust') {
    check(
      'FE8.Rust.fields.blocked',
      (await s.strip.isVisible()) &&
        (await s.model.isVisible()) &&
        !(await s.quota.count()) &&
        !s.writesOnly().length &&
        writes.filter((u) => u === appearance).length === 1,
      '明确报告设置 422，未清空原状态栏，没有重复派发或目标写入',
    )
    return
  }
  check(
    'W20-003',
    !(await s.strip.count()) && revision === 1,
    '九项状态字段全部主动关闭并保存，当前会话不残留空状态栏',
  )
  await fieldOrder()
  await resize()
  assert.ok(!s.writesOnly().length && writes.filter((u) => u === appearance).length === revision)
}
await pair(() => fixture(narrow, run, allow))
