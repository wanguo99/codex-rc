import assert from 'node:assert/strict'
import {
  api,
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

const python = mode === 'python'
const exact = (root, text) => root.getByText(text, { exact: true })
const active = (locator) => locator.evaluate((el) => el === document.activeElement)
const inert = (page) => page.locator('main.chat').evaluate((el) => el.inert)
const dialog = (p, name) => p.getByRole('dialog', { name, exact: true })
const selected = (view, name) => view.getByRole('combobox', { name, exact: true })
const profileId = 'fixture-current'
const description = 'Synthetic profile for the next turn'
const branch = 'fixture/' + 'long-topic-'.repeat(10) + 'end'
function permit(state, req) {
  if (!state.path || req.method() !== 'PATCH') return false
  if (req.url() === state.base + '/preferences') {
    const { connectionEpoch, scope, revision, data } = req.postDataJSON()
    return (
      !!connectionEpoch &&
      !!scope &&
      Number.isSafeInteger(revision) &&
      Object.keys(data).sort().join() === 'manualOrder,pins,seen' &&
      !data.pins.length &&
      !data.manualOrder.length &&
      Object.keys(data.seen).length === 1 &&
      !!data.seen[state.id]
    )
  }
  if (!req.url().startsWith(state.path + '/reading?')) return false
  const query = new URL(req.url()).searchParams
  return !!query.get('epoch') && !!query.get('scope') && query.get('archived') === 'false'
}
async function attach(s, page, writes, activate) {
  const requests = []
  page.on('request', (req) => {
    if (req.url().startsWith(api)) requests.push(req.url().split('?')[0])
  })
  await page.goto(origin)
  const [index] = await Promise.all([
    page.waitForResponse(api + 'targets'),
    login(page, 'admin', password, activate),
  ])
  const [target] = (await index.json()).items
  s.base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: exact(page, 'alpha current') })
  await row.waitFor()
  s.id = await row.getAttribute('data-thread-id')
  s.path = s.base + '/threads/' + encodeURIComponent(s.id)
  const [transcript, limits] = await Promise.all([
    page.waitForResponse((r) => r.url().startsWith(s.path + '/transcript?')),
    page.waitForResponse(s.base + '/limits'),
    activate(row),
  ])
  const data = await transcript.json()
  s.epoch = data.epoch
  await exact(page.locator('.transcript'), 'alpha paired message').waitFor()
  const strip = page.locator('.session-status-bar')
  const primary = strip.locator('.status-row-primary')
  const secondary = strip.locator('.status-row-secondary')
  const model = strip.getByRole('button', { name: /^模型与权限：/ })
  const strength = strip.getByRole('button', { name: /^推理强度：/ })
  const policy = strip.locator('.permission-control')
  const fold = strip.locator('.status-fold')
  const quota = strip.locator('.quota-control')
  await model.waitFor()
  if (python) await quota.waitFor()
  const usage = await limits.json()
  const settings = dialog(page, '模型与权限设置')
  const view = dialog(page, '账户额度')
  Object.assign(s, {
    page,
    writes,
    activate,
    requests,
    usage,
    strip,
    primary,
    secondary,
    model,
    strength,
    policy,
    fold,
    quota,
    settings,
    view,
    upper: button(settings, '关闭模型与权限设置'),
    lower: button(settings, '关闭'),
    choice: selected(settings, '模型'),
    effort: selected(settings, '推理强度'),
    profile: selected(settings, '后续轮次权限模式'),
    apply: button(settings, '应用模型'),
    applyPolicy: button(settings, '应用权限模式'),
    fast: settings.getByRole('switch', { name: 'Fast' }),
    writesOnly: () => writes.filter((url) => url.startsWith(s.path) && !url.startsWith(s.path + '/reading?')),
  })
  check(
    'FE8.status.scope',
    !!s.epoch &&
      data.targetId === target.id &&
      data.threadId === s.id &&
      limits.ok() &&
      (python
        ? usage.available && usage.items.length === 1
        : limits.headers()['x-rc-stub'] === 'true' &&
          !usage.available &&
          !usage.items.length &&
          !(await quota.count())),
    python ? '固定合成会话与连接代次，原生额度快照可用' : '相同作用域，Rust 额度为占位响应，无虚构额度入口',
  )
  return s
}
async function status(s) {
  const { strip, primary, secondary, model, strength, policy, fold, activate } = s
  if (python) await fold.waitFor()
  else
    await s.page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
    )
  if (await fold.count()) {
    const collapsed = async () =>
      (await fold.getAttribute('aria-expanded')) === 'false' &&
      (await primary.isVisible()) &&
      (await secondary.isHidden()) &&
      (await fold.isVisible())
    const expanded = async () =>
      (await fold.getAttribute('aria-expanded')) === 'true' &&
      (await fold.getAttribute('aria-controls')) === (await secondary.getAttribute('id')) &&
      (await primary.isVisible()) &&
      (await secondary.isVisible()) &&
      (await secondary.evaluate((el) => getComputedStyle(el).flexWrap === 'wrap'))
    if (!narrow) {
      await fold.hover()
      check(
        'W20-236',
        (await collapsed()) &&
          (await fold.getAttribute('title')) === '展开会话状态' &&
          (await fold.getAttribute('aria-label')) === '展开会话状态',
        '悬停折叠入口，提示与辅助名为展开，未触发状态切换',
      )
    }
    await activate(fold)
    check(
      narrow ? 'W20-022' : 'W20-021',
      await expanded(),
      '主操作展开次行，aria-controls 指向可换行的可见内容',
    )
    if (!narrow) {
      await fold.hover()
      check(
        'W20-237',
        (await expanded()) &&
          (await fold.getAttribute('title')) === '收起会话状态' &&
          (await fold.getAttribute('aria-label')) === '收起会话状态',
        '展开后悬停提示与辅助名均为收起，次行保持可见',
      )
    }
    await activate(fold)
    check(narrow ? 'W20-026' : 'W20-025', await collapsed(), '主操作只收起次行，主行与再次展开入口保留')
    for (const [key, open, close] of [
      ['Enter', 'W20-023', 'W20-027'],
      ['Space', 'W20-024', 'W20-028'],
    ]) {
      await fold.press(key)
      check(open, await expanded(), key + ' 展开次行，辅助关联指向可换行内容')
      await fold.press(key)
      check(close, await collapsed(), key + ' 只收起次行，主行和入口仍可见')
    }
    await activate(fold)
  } else
    check(
      'FE8.status.single',
      !python && (await primary.isVisible()) && (await secondary.isVisible()) && !(await fold.count()),
      '当前服务提供的简短状态可直接显示两行内容，无折叠操作证据',
    )
  await policy.waitFor()
  check('W20-009', await exact(strip, '已连接').isVisible(), '当前目标和连接代次有效，次行显示已连接')
  if (python) {
    check(
      'W20-004',
      (await model.innerText()) === 'demo ▾' &&
        (await model.getAttribute('aria-label')) === '模型与权限：demo',
      '控制快照中的当前模型与状态栏文字、辅助名称一致',
    )
    check(
      'W20-005',
      (await strength.innerText()) === 'low ▾' &&
        (await strength.getAttribute('aria-label')) === '推理强度：low',
      '状态栏显示当前推理强度与辅助名称',
    )
    check(
      'W20-012',
      (await policy.innerText()) === '权限 ' + profileId + ' ▾' &&
        (await policy.getAttribute('aria-label')) === '权限 ' + profileId + '，选择权限模式',
      '状态栏显示原生命名配置 ID 与权限切换辅助名称',
    )
    const git = exact(strip, 'Git ' + branch)
    check('W20-007', await git.isVisible(), '完整的合成分支名保留在次行')
    if (!narrow) {
      await git.hover()
      check('W20-008', (await git.getAttribute('title')) === branch, '悬停较长分支字段可读完整 title')
      await policy.hover()
      check(
        'W20-013',
        (await policy.getAttribute('title')) === '权限 ' + profileId,
        '权限项 title 保留原始配置 ID',
      )
    }
  }
}
async function quota(s) {
  if (!python) return
  const { page, requests, base, usage, activate, quota, view, strip } = s
  const reset = strip.locator('.quota-reset-control')
  if (!narrow) {
    await quota.hover()
    check(
      'W20-074',
      (await quota.getAttribute('title')) === '额度 75% · 60%' &&
        (await quota.innerText()) === '额度 75% · 60% ▾',
      '悬停可读完整两窗百分比，不标为旧快照',
    )
    await reset.hover()
    const expected = await page.evaluate((windows) => {
      const pad = (n) => String(n).padStart(2, '0')
      return (
        '额度重置时间（浏览器本地时间）：' +
        windows
          .map(({ resetsAt }, i) => {
            const d = new Date(resetsAt * 1000)
            return (
              (i ? '7d ' : '5h ') +
              d.getFullYear() +
              '/' +
              pad(d.getMonth() + 1) +
              '/' +
              pad(d.getDate()) +
              ' (周' +
              '日一二三四五六'[d.getDay()] +
              ') ' +
              pad(d.getHours()) +
              ':' +
              pad(d.getMinutes())
            )
          })
          .join(' · ')
      )
    }, usage.items[0].windows)
    check(
      'W20-094',
      (await reset.getAttribute('title')) === expected,
      '按浏览器本地时间独立核对两窗完整年月日、星期与时分',
    )
  }
  const dismiss = button(view, '关闭额度详情')
  const open = async (key) => {
    if (key) await quota.press(key)
    else await activate(quota)
    await view.waitFor()
    return (
      (await active(dismiss)) &&
      (await inert(page)) &&
      (await view.getAttribute('aria-modal')) === 'true' &&
      (await exact(view, '配对额度').isVisible())
    )
  }
  const closed = async () => {
    await view.waitFor({ state: 'detached' })
    return (await active(quota)) && !(await inert(page))
  }
  const reads = () => requests.filter((url) => [base + '/limits', base + '/account'].includes(url)).length
  for (const [key, opened, ended] of [
    ['Enter', 'W20-044', 'W20-118'],
    ['Space', 'W20-045', 'W20-119'],
  ]) {
    const before = reads()
    check(
      opened,
      (await open(key)) && reads() === before,
      key + ' 打开当前额度快照，未增加额度或账户请求，聊天区域暂不可交互',
    )
    if (key === 'Enter') {
      await page.keyboard.press('Tab')
      check(
        'W20-114',
        (await active(dismiss)) && (await view.locator('button').count()) === 1,
        'Tab 在唯一关闭按钮内循环',
      )
      await page.keyboard.press('Shift+Tab')
      check(
        'W20-115',
        (await active(dismiss)) && (await inert(page)),
        'Shift+Tab 仍聚焦关闭按钮，未进入聊天控件',
      )
    }
    await page.keyboard.press(key)
    check(ended, (await closed()) && reads() === before, key + ' 关闭只读窗口，恢复聊天操作及原始焦点')
  }
  assert.ok(await open())
  await page.keyboard.press('Escape')
  check(
    'W20-120',
    (await closed()) && !s.writesOnly().length,
    'Esc 关闭额度窗口，恢复原按钮焦点及聊天操作，无设置写入',
  )
  if (!narrow) {
    assert.ok(await open())
    await page.mouse.click(4, 4)
    check(
      'W20-121',
      (await closed()) && !s.writesOnly().length,
      '鼠标在遮罩起止后关闭额度窗口，恢复原按钮焦点及聊天操作',
    )
  }
}
async function settings(s, entry, key, current = profileId) {
  const { page, path, activate, settings, choice, effort, profile, apply, applyPolicy, upper } = s
  const [catalog, profiles] = await Promise.all([
    page.waitForResponse(path + '/models'),
    page.waitForResponse(path + '/permission-profiles'),
    key ? entry.press(key) : activate(entry),
  ])
  await settings.waitFor()
  await exact(settings, '读取原生配置…').waitFor({ state: 'detached' })
  assert.ok(
    (await active(upper)) && (await inert(page)) && (await settings.getAttribute('aria-modal')) === 'true',
  )
  assert.ok([catalog, profiles].every((r) => r.ok() && r.request().method() === 'GET'))
  const [models, permissions] = await Promise.all([catalog.json(), profiles.json()])
  if (python) {
    assert.deepEqual(
      models.items.map((m) => m.model),
      ['demo', 'demo-next', 'limited'],
    )
    assert.deepEqual(
      permissions.items.map((m) => m.id),
      ['restricted', profileId, 'fixture-next', 'fixture-other'],
    )
    assert.equal(permissions.current, current)
    assert.equal(await profile.inputValue(), current)
    assert.ok((await applyPolicy.isDisabled()) && (await choice.isEnabled()) && (await effort.isEnabled()))
  } else {
    assert.ok([catalog, profiles].every((r) => r.headers()['x-rc-stub'] === 'true'))
    assert.ok(!models.items.length && !permissions.items.length)
    assert.ok(
      (await choice.isDisabled()) &&
        (await effort.isDisabled()) &&
        (await profile.isDisabled()) &&
        (await apply.isDisabled()) &&
        (await applyPolicy.isDisabled()),
    )
  }
  return true
}
async function closeSettings(s, entry, action) {
  const { page, settings } = s
  await action()
  await settings.waitFor({ state: 'detached' })
  return (await active(entry)) && !(await inert(page))
}
async function focus(s) {
  const { upper, lower, page } = s
  assert.ok(await active(upper))
  await page.keyboard.press('Shift+Tab')
  check(
    'W20-214',
    (await active(lower)) && (await lower.isEnabled()) && (await lower.isVisible()),
    '顶部关闭按钮反向循环到可用底部关闭按钮',
  )
  await page.keyboard.press('Tab')
  check(
    'W20-213',
    (await active(upper)) && (await upper.isEnabled()) && (await upper.isVisible()),
    '底部顺向循环到可见且可用的顶部关闭按钮',
  )
}
async function choose(field, value) {
  if (narrow) await field.tap()
  await field.selectOption(value)
  assert.equal(await field.inputValue(), value)
}
async function localChanges(s) {
  const { settings, choice, effort, profile, applyPolicy, fast, apply } = s
  const clean = () => !s.writesOnly().length
  check(
    'W20-129',
    (await choice.inputValue()) === 'demo' &&
      (await effort.inputValue()) === 'low' &&
      (await fast.getAttribute('aria-checked')) === 'false' &&
      (await exact(settings, '设置仅作用于当前连接和会话的后续轮次。').isVisible()),
    '模型、推理强度与初始快速档位匹配，提示只影响后续轮次',
  )
  check(
    'W20-175',
    (await profile.inputValue()) === profileId &&
      (await exact(settings, '当前权限模式：' + profileId).isVisible()),
    '当前允许的命名配置在目录和说明中一致',
  )
  check(
    'W20-181',
    (await profile.locator('option:checked').isEnabled()) && (await applyPolicy.isDisabled()) && clean(),
    '当前项虽允许使用，禁止重复应用',
  )
  const restricted = profile.locator('option[value=restricted]')
  await profile.evaluate((el) => {
    el.value = 'restricted'
    el.dispatchEvent(new Event('change', { bubbles: true }))
  })
  check(
    'W20-182',
    (await restricted.isDisabled()) &&
      (await restricted.innerText()).trim() === 'restricted（策略限制）' &&
      (await profile.inputValue()) === 'restricted' &&
      (await applyPolicy.isDisabled()) &&
      clean(),
    '禁用项明确提示策略限制，合成 change 也不能解锁应用',
  )
  await choose(profile, 'fixture-next')
  if (narrow)
    check(
      'W20-179',
      (await applyPolicy.isEnabled()) && (await profile.inputValue()) === 'fixture-next' && clean(),
      '窄屏点按权限下拉框后通过选项接口选择允许且不同的配置，未验证系统选择器',
    )
  assert.ok(await exact(settings, description).isVisible())
  await profile.selectOption('fixture-other')
  check(
    'W20-184',
    (await applyPolicy.isEnabled()) && !(await exact(settings, description).count()) && clean(),
    '已见上项说明，改选无说明的命名项后没有残留',
  )
  await profile.selectOption('fixture-next')
  await profile.selectOption('')
  check(
    'W20-183',
    (await profile.inputValue()) === '' &&
      (await applyPolicy.isDisabled()) &&
      !(await exact(settings, description).count()) &&
      clean(),
    '权限回到空占位，说明移除且禁止应用',
  )
  await choice.selectOption('limited')
  check(
    'W20-151',
    (await effort.inputValue()) === '' &&
      (await effort.isEnabled()) &&
      (await effort.locator('option[value=low]').isEnabled()) &&
      clean(),
    '当前默认强度不受支持，清空预选且保留真实可选项',
  )
  await choice.selectOption('')
  check(
    'W20-149',
    (await choice.inputValue()) === '' &&
      (await effort.isDisabled()) &&
      (await apply.isDisabled()) &&
      clean(),
    '清空模型后不能选择强度或应用模型',
  )
}
async function speeds(s) {
  const { fast, activate, choice, effort } = s
  const state = async (enabled) =>
    (await fast.getAttribute('aria-checked')) === String(enabled) &&
    (await fast.innerText()) === (enabled ? 'Fast 开启' : 'Fast 关闭') &&
    !s.writesOnly().length
  for (const [key, on, off] of [
    [null, narrow ? 'W20-163' : 'W20-162', narrow ? 'W20-167' : 'W20-166'],
    ['Enter', 'W20-164', 'W20-168'],
    ['Space', 'W20-165', 'W20-169'],
  ]) {
    const toggle = () => (key ? fast.press(key) : activate(fast))
    assert.ok((await state(false)) && (await fast.isEnabled()))
    await toggle()
    check(on, await state(true), '当前目录只提供 priority，开启 Fast 后核对开关与文字，仅更新本地选择')
    await toggle()
    check(off, await state(false), '初始档位为空，关闭 Fast 后核对辅助状态与文字，未写入')
  }
  await activate(fast)
  assert.ok(await state(true))
  await choose(choice, 'demo-next')
  check(
    narrow ? 'W20-146' : 'W20-145',
    (await choice.inputValue()) === 'demo-next' &&
      (await effort.inputValue()) === 'medium' &&
      (await state(false)),
    narrow
      ? '窄屏点按后通过选项接口选择新模型，联动默认强度和快速档位，未验证系统选择器'
      : '按目录值选择下一模型，联动强度与快速档位',
  )
  check(
    'W20-246',
    (await fast.isDisabled()) && (await state(false)),
    '撤销未保存的临时快速档位，并禁用新模型不支持的开关',
  )
  check(
    'W20-161',
    (await fast.isDisabled()) && (await choice.inputValue()) === 'demo-next' && (await state(false)),
    '改选没有快速档的模型时不能再次开启',
  )
}
async function exits(s) {
  const { page, model, strength, policy, activate, upper, lower, choice, profile, settings: panel } = s
  const script = [
    [model, 'Enter', 'W20-032', () => upper.press('Enter'), 'W20-217'],
    [model, 'Space', 'W20-033', () => upper.press('Space'), 'W20-218'],
    [strength, 'Enter', 'W20-036', () => lower.press('Enter'), 'W20-221'],
    [strength, 'Space', 'W20-037', () => lower.press('Space'), 'W20-222'],
    [policy, null, narrow ? 'W20-039' : 'W20-038', () => activate(upper), narrow ? 'W20-216' : 'W20-215'],
    [policy, 'Enter', 'W20-040', () => activate(lower), narrow ? 'W20-220' : 'W20-219'],
    [policy, 'Space', 'W20-041', () => page.keyboard.press('Escape'), 'W20-223'],
    [
      policy,
      null,
      null,
      () => (narrow ? page.touchscreen.tap(4, 4) : page.mouse.click(4, 4)),
      narrow ? 'W20-225' : 'W20-224',
    ],
  ]
  for (const [entry, key, opened, action, closed] of script) {
    await settings(s, entry, key)
    if (python) {
      assert.equal(await choice.inputValue(), 'demo')
      assert.equal(await profile.inputValue(), profileId)
    }
    if (opened === 'W20-032') {
      await focus(s)
      if (python) await localChanges(s)
    }
    if (python && opened === 'W20-033') await speeds(s)
    if (python) await choice.selectOption('demo-next')
    if (!opened && !narrow) {
      const bounds = await panel.getByRole('heading').first().boundingBox()
      await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2)
      await page.mouse.down()
      await page.mouse.move(4, 4, { steps: 5 })
      await page.mouse.up()
      check(
        python ? 'W20-226' : 'FE8.Rust.status.drag',
        (await panel.isVisible()) &&
          (python ? (await choice.inputValue()) === 'demo-next' : await choice.isDisabled()) &&
          !s.writesOnly().length,
        '从面板拖到外侧不关闭，保留本地选择或占位禁用态',
      )
    }
    const returned = await closeSettings(s, entry, action)
    if (opened)
      check(
        python ? opened : 'FE8.Rust.status.' + opened.slice(-3),
        returned && !s.writesOnly().length,
        python
          ? '由指定手势打开当前会话设置，真实读取两份目录，关闭后焦点回原入口'
          : '打开两份只读占位响应对应的窗口，所有选择和写入均禁用，关闭后恢复焦点',
      )
    check(
      python ? closed : 'FE8.Rust.exit.' + closed.slice(-3),
      returned && (await panel.isHidden()) && !s.writesOnly().length,
      python
        ? '关闭后原入口恢复焦点，未提交选择、发送指令或停止会话'
        : '安全关闭占位窗口，原始入口恢复焦点，无写入',
    )
  }
}
const state = {}
async function run(page, writes, activate) {
  const s = await attach(state, page, writes, activate)
  await status(s)
  await quota(s)
  await exits(s)
  check(
    'FE8.status.readonly',
    !s.writesOnly().length &&
      !s.requests.includes(s.base + '/account') &&
      s.requests.filter((p) => p === s.path + '/models').length === 8 &&
      s.requests.filter((p) => p === s.path + '/permission-profiles').length === 8,
    '八次独立打开均各读一份模型和权限目录，没有账户查询、设置或会话写入',
  )
}
export { attach, permit, settings, closeSettings }
if (process.argv[1] === import.meta.filename)
  await pair(() => fixture(narrow, run, (req) => permit(state, req)))
