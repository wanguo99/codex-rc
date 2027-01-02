import assert from 'node:assert/strict'
import {
  api,
  auth,
  origin,
  mode,
  password,
  login,
  button,
  field,
  check,
  pair,
  fixture,
} from './registry_fixture.mjs'

const path = api + 'appearance'
const permit = (req) => req.method() === 'PUT' && req.url() === path
const reply = (page, method = 'GET') =>
  page.waitForResponse((r) => r.url() === path && r.request().method() === method)
async function start(page, activate) {
  await page.goto(origin)
  const [initial, { deviceId }] = await Promise.all([reply(page), login(page, 'admin', password, activate)])
  assert.ok(deviceId && initial.ok() && (await initial.request().headerValue('x-rc-device')) === deviceId)
  return { deviceId, view: await initial.json() }
}

// Only the peer uses the older schema. The application always sends its full settings.
async function seed(page, deviceId, revision, theme) {
  const settings = {
    theme,
    chatWidth: 80,
    statusFields: [],
    renderAllMessages: false,
    autoInteractionPopup: true,
    terminalPasteEnter: true,
    confirmSystemPaste: true,
    mutedSessions: [],
  }
  const view = await page.evaluate(
    async ({ deviceId, path, body }) => {
      const r = await fetch(path, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', 'X-RC-Device': deviceId },
        redirect: 'error',
        body: JSON.stringify(body),
      })
      return r.ok ? r.json() : null
    },
    { path, deviceId, body: { revision, settings } },
  )
  assert.equal(view.revision, revision + 1)
  assert.equal(view.settings.theme, theme)
  return view
}
async function exercise(page, writes, activate, peer, other, light) {
  const own = await start(page, activate)
  assert.notEqual(own.deviceId, other.deviceId)
  assert.deepEqual(own.view, light)
  const picker = field(page, '界面模式')
  const outer = page.locator('.rail-theme-picker')
  const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
  const action = (name) => button(panel, name)
  const tab = (name) => panel.getByRole('tab', { name, exact: true })
  const rail = button(page, '系统设置')
  const toggle = page.locator('.rail-footer .rail-toggle')
  const title = field(panel, '主题')
  const width = field(panel, '正文宽度百分比')
  const close = async () => {
    await activate(action('关闭设置'))
    await panel.waitFor({ state: 'detached' })
  }
  const open = async (snapshot) => {
    const [read] = await Promise.all([reply(page), activate(rail)])
    assert.equal(await read.request().headerValue('x-rc-device'), own.deviceId)
    assert.deepEqual(await read.json(), snapshot)
    await tab('外观').waitFor()
    assert.equal(await tab('外观').getAttribute('aria-selected'), 'true')
    assert.ok(await picker.isDisabled())
  }
  const hint = async (theme, label, id) => {
    const url = page.url()
    for (const colorScheme of ['dark', 'light']) {
      await page.emulateMedia({ colorScheme })
      const resolved = theme === 'system' ? colorScheme : theme
      await page.locator('html[data-theme="' + resolved + '"]').waitFor()
      await outer.locator(resolved === 'dark' ? '.rail-theme-moon' : '.rail-theme-sun').waitFor()
      await outer.hover()
      await outer.locator('.rail-label').waitFor()
      check(
        id,
        (await outer.getAttribute('title')) === label &&
          (await outer.locator('.rail-label').innerText()) === label &&
          (await picker.inputValue()) === theme &&
          page.url() === url &&
          page.context().pages().length === 1 &&
          !(await page.getByRole('dialog').count()) &&
          writes.length === 1,
        '独立设备读取旧字段集的真实修订，系统为' +
          (colorScheme === 'dark' ? '深色' : '浅色') +
          '时悬停仍显示' +
          label +
          '，图标按最终主题变化，未打开对话框、跳转或写入',
      )
    }
  }
  await hint('light', '浅色模式', 'W24-723')
  assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
  assert.equal(await toggle.getAttribute('aria-label'), '固定侧栏')
  await open(light)
  check(
    'W24-001.preview',
    (await toggle.getAttribute('aria-expanded')) === 'false' &&
      (await toggle.getAttribute('aria-label')) === '固定侧栏' &&
      (await title.inputValue()) === 'light' &&
      (await width.inputValue()) === '80',
    '从未固定悬停预览进入外观，读取当前设备的 H015，收回预览且未固定',
  )
  await activate(action('恢复默认'))
  assert.equal(await title.inputValue(), 'dark')
  assert.equal(await width.inputValue(), '90')
  await activate(tab('更新'))
  assert.ok(!(await action('恢复默认').isVisible()) && !(await action('保存设置').isVisible()))
  await close()
  await toggle.press('Enter')
  await open(light)
  check(
    'W24-001.pinned',
    (await toggle.getAttribute('aria-expanded')) === 'true' &&
      (await toggle.getAttribute('aria-label')) === '取消固定',
    '固定后再次打开直接显示外观，重新读取且保留固定侧栏',
  )
  check(
    'W24-097.cancel',
    (await title.inputValue()) === 'light' &&
      (await width.inputValue()) === '80' &&
      (await picker.inputValue()) === 'light' &&
      writes.length === 1,
    '恢复默认显示深色和 90%，转到更新后无提交控件，关闭重开原浅色和 80% 不变，修订不变、无写入',
  )
  await close()
  // Lose only the next settings read after the server returned a real response.
  await page.evaluate((path) => {
    const send = window.fetch
    window.fetch = async (...args) => {
      const r = await send(...args)
      if (r.url === path && r.ok) {
        window.fetch = send
        await r.clone().text()
        return new Response(null, { status: 422 })
      }
      return r
    }
  }, path)
  const [lost] = await Promise.all([reply(page), activate(rail)])
  assert.deepEqual(await lost.json(), light)
  await panel.getByRole('alert').filter({ hasText: '个人设置同步失败' }).waitFor()
  check(
    'W24-001.read',
    (await toggle.getAttribute('aria-expanded')) === 'true' &&
      (await title.inputValue()) === 'light' &&
      (await width.inputValue()) === '80' &&
      (await picker.isDisabled()) &&
      writes.length === 1,
    '仅将浏览器收到的 H015 换成拒绝，提示同步失败并保留本机外观、固定偏好与编辑锁，未自动写入',
  )
  await close()
  const system = await seed(peer, other.deviceId, light.revision, 'system')
  const [fresh] = await Promise.all([reply(page), page.reload()])
  assert.deepEqual(await fresh.json(), system)
  await hint('system', '跟随系统', 'W24-724')
  await open(system)
  await activate(action('恢复默认'))
  const traffic = []
  page.on('request', (r) => {
    if (r.url() === path) traffic.push(r.method())
  })
  // Observe a lost confirmation after a real Python commit, or the actual Rust refusal.
  if (mode === 'python')
    await page.evaluate((path) => {
      const send = window.fetch
      window.fetch = async (...args) => {
        const r = await send(...args)
        if (r.url === path && String(args[1]?.method || args[0]?.method) === 'PUT') {
          window.fetch = send
          await r.clone().text()
          throw new TypeError('receipt unavailable')
        }
        return r
      }
    }, path)
  const [put, read] = await Promise.all([reply(page, 'PUT'), reply(page), activate(action('保存设置'))])
  assert.equal(put.status(), mode === 'python' ? 200 : 422)
  assert.equal(await put.request().headerValue('x-rc-device'), own.deviceId)
  const { revision, settings } = put.request().postDataJSON()
  assert.equal(revision, system.revision)
  assert.deepEqual(settings.chatButtons, ['plan', 'terminal', 'planMode'])
  assert.deepEqual(settings.statusFields, [
    'model',
    'effort',
    'git',
    'context',
    'quota',
    'connection',
    'permission',
    'resetTime',
    'resetCountdown',
  ])
  assert.deepEqual(settings.sessionMenuActions, ['plan', 'goal', 'children', 'copyResume'])
  assert.deepEqual(settings.sessionMenuOrder, [
    'pin',
    'rename',
    'mute',
    'copyId',
    'search',
    'details',
    'plan',
    'goal',
    'children',
    'copyResume',
    'unarchive',
    'delete',
  ])
  assert.deepEqual(settings.mutedSessions, [])
  check(
    'W24-097.request',
    settings.theme === 'dark' &&
      settings.chatWidth === 90 &&
      settings.chatSwipeLeft === 'plan' &&
      settings.planStageOrder === (system.settings.planStageOrder ?? 'reverse') &&
      !['railPinned', 'width', 'sessionSort'].some((k) => Object.hasOwn(settings, k)),
    '恢复后提交核对九个状态字段、三个按钮、四个常用项和全部顺序、空勿扰、左滑计划、阶段顺序和设备字段隔离，仅核对请求内容',
  )
  const current = mode === 'python' ? await put.json() : system
  assert.deepEqual(await read.json(), current)
  await panel.getByRole('alert').filter({ hasText: '个人设置未确认保存，请重新打开设置核对。' }).waitFor()
  assert.equal(await title.inputValue(), 'dark')
  assert.equal(await width.inputValue(), '90')
  assert.ok(await action('保存设置').isEnabled())
  assert.deepEqual(traffic, ['PUT', 'GET'])
  assert.deepEqual(writes, [auth + 'login', path])
  assert.ok(!(await panel.getByRole('status').filter({ hasText: '已保存' }).count()))
  await close()
  await open(current)
  check(
    'W24-105.reopen',
    (await title.inputValue()) === current.settings.theme &&
      writes.length === 2 &&
      !(await panel.getByRole('alert').count()),
    (mode === 'python' ? '真实 H016 已保存，只丢交付' : '真实 H016 拒绝 422') +
      '，提示重新打开核对，保留编辑且未报成功，只回读一次且不重发，重开与服务端一致',
  )
}
await pair(() =>
  fixture(
    false,
    async (peer, writes, activate) => {
      const other = await start(peer, activate)
      const light = await seed(peer, other.deviceId, other.view.revision, 'light')
      await fixture(false, (...args) => exercise(...args, peer, other, light), permit)
      assert.deepEqual(writes, [auth + 'login', path, path])
    },
    permit,
  ),
)
