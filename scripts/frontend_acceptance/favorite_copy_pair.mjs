import assert from 'node:assert/strict'
import {
  api,
  auth,
  narrow,
  mode,
  password,
  origin,
  button,
  login,
  fixture,
  pair,
  check,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'

const settings = api + 'appearance'
const python = mode === 'python'
const action = '复制会话 ID'
const favorite = ['plan', 'goal', 'children', 'copyResume', 'copyId']
const menu = (page) => page.getByRole('dialog', { name: '会话管理', exact: true })
const common = (page) => menu(page).getByRole('region', { name: '常用操作', exact: true })
const option = (page) => button(common(page), action)
const appearance = (page, method = 'GET') =>
  page.waitForResponse((r) => r.url() === settings && r.request().method() === method)

async function open(page, activate, reader) {
  await page.goto(origin)
  const targetList = page.waitForResponse(api + 'targets')
  const saved = appearance(page)
  const actor = await login(page, 'admin', password, activate)
  const [target] = (await (await targetList).json()).items
  const base = api + 'targets/' + encodeURIComponent(target.id)
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha current', { exact: true }) })
  const thread = await row.getAttribute('data-thread-id')
  assert.ok(thread && target.manageable && target.connectionState === 'online' && actor.deviceId)
  reader.select(base, thread)
  await activate(row.locator('.thread-row'))
  await page.getByLabel('会话消息输入', { exact: true }).waitFor()
  await activate(button(page, '当前会话更多操作'))
  await common(page).waitFor()
  return { actor, thread, base, initial: await (await saved).json() }
}

async function save(page, writes, activate, reader, allow) {
  const { initial } = await open(page, activate, reader)
  assert.equal(await option(page).count(), 0)
  await activate(button(menu(page), '编辑常用操作'))
  const editor = menu(page).locator('.session-menu-editor')
  await activate(button(editor, '添加复制会话 ID'))
  const reread = python ? null : appearance(page)
  allow(initial.revision)
  const [response] = await Promise.all([appearance(page, 'PUT'), activate(button(editor, '保存'))])
  if (python) {
    await option(page).waitFor()
    const result = await response.json()
    check(
      'FE2.favorite.persist',
      response.ok() &&
        result.revision === initial.revision + 1 &&
        result.settings.sessionMenuActions.join() === favorite.join() &&
        writes.filter((x) => x === settings).length === 1,
      'Python 通过完整设置真实保存常用区，操作仅提交一次',
    )
  } else {
    await editor.getByRole('alert').waitFor()
    assert.deepEqual(await (await reread).json(), initial)
    await activate(button(editor, '取消'))
    await common(page).waitFor()
    check(
      'FE2.favorite.refusal',
      response.status() === 422 &&
        writes.filter((x) => x === settings).length === 1 &&
        !(await option(page).count()),
      'Rust 真实 H016 拒绝完整设置，H015 仍为原值，取消后常用区没有复制项',
    )
  }
}

// Separate fresh browser only. This does not change the protected API or any authorization result.
async function project(page) {
  await page.addInitScript(
    ({ settings, favorite }) => {
      const fetch = window.fetch
      window.projected = 0
      window.fetch = async (input, init) => {
        const response = await fetch(input, init)
        if (new URL(input, location.href).href !== settings || init?.method !== 'GET' || !response.ok)
          return response
        const data = await response.json()
        window.projected++
        return Response.json({ ...data, settings: { ...data.settings, sessionMenuActions: favorite } })
      }
    },
    { settings, favorite },
  )
}
async function copy(page, activate, thread, actor, archived) {
  const click = option(page)
  await click.waitFor()
  await page.evaluate(
    ({ thread, url }) => {
      const state = (window.copyCheck = { verified: false, count: 0, correct: false })
      let ready = false
      const fetch = window.fetch
      window.fetch = async (input, init) => {
        const answer = await fetch(input, init)
        if (new URL(input, location.href).href === url && answer.ok && init?.method === 'GET') ready = true
        return answer
      }
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          async writeText(value) {
            state.count++
            state.verified = ready
            state.correct = value === thread
          },
        },
      })
    },
    { thread, url: auth + 'session' },
  )
  const [verified] = await Promise.all([page.waitForResponse(auth + 'session'), activate(click)])
  const session = await verified.json()
  await menu(page).getByText('已复制会话 ID', { exact: true }).waitFor()
  const seen = await page.evaluate(() => window.copyCheck)
  const normal = narrow ? 'W07-153' : 'W07-136'
  check(
    archived ? (narrow ? 'W07-158' : 'W07-141') : python ? normal : normal + '.controlled',
    session.authenticated &&
      session.deviceId === actor.deviceId &&
      seen.count === 1 &&
      seen.verified &&
      seen.correct &&
      (await common(page).isVisible()) &&
      (!archived || !(await button(common(page), '复制终端恢复命令').count())),
    (python ? '通过真实个人设置加载常用区。' : '仅独立浏览器在真实 H015 加入常用区显示字段，未保存。') +
      (archived ? '归档' : '普通') +
      '会话从常用区点击，真实 H027 复核同设备后内存剪贴板只收到此行原号一次，显示确认。未访问系统剪贴板',
  )
}
async function verify(page, writes, activate, reader) {
  if (!python) await project(page)
  const { thread, actor, base, initial } = await open(page, activate, reader)
  if (python) assert.deepEqual(initial.settings.sessionMenuActions, favorite)
  else
    assert.ok(
      (await page.evaluate(() => window.projected)) > 0 &&
        !initial.settings?.sessionMenuActions?.includes('copyId'),
    )
  await copy(page, activate, thread, actor, false)
  await activate(button(menu(page), '关闭会话管理'))
  if (narrow) await activate(button(page, '返回会话列表'))
  await page.getByLabel('筛选类型', { exact: true }).selectOption('status')
  const query = page.waitForResponse(
    (r) => r.url().startsWith(base + '/threads?') && new URL(r.url()).searchParams.get('archived') === 'true',
  )
  await page.getByLabel('筛选值', { exact: true }).selectOption('archived')
  const response = await query
  const row = page.locator('.thread-entry').filter({ has: page.getByText('alpha archive', { exact: true }) })
  if (!python) {
    await page
      .locator('.thread-list')
      .getByText(/会话暂不可用/)
      .waitFor()
    check(
      narrow ? 'W07-158.blocked' : 'W07-141.blocked',
      response.status() === 422 &&
        response.headers()['x-rc-stub'] === 'true' &&
        !(await row.count()) &&
        !(await page.locator('.thread-entry').count()) &&
        !(await menu(page).count()) &&
        !writes.includes(settings),
      'Rust 归档目录真实拒绝并标记占位，界面提示会话暂不可用，没有归档行或执行复制',
    )
    return
  }
  const archived = await row.getAttribute('data-thread-id')
  const data = await response.json()
  assert.ok(
    response.ok() &&
      archived &&
      archived !== thread &&
      data.threads.length === 1 &&
      data.threads[0].id === archived &&
      !writes.includes(settings),
  )
  await activate(row.locator('.thread-row'))
  await activate(button(page, '当前会话更多操作'))
  await copy(page, activate, archived, actor, true)
}
await pair(async () => {
  const reader = readerAccess()
  let revision
  const permit = (req) => {
    if (req.url() !== settings || req.method() !== 'PUT' || revision === undefined) return reader.permit(req)
    const sent = req.postDataJSON()
    if (sent.revision !== revision || sent.settings.sessionMenuActions.join() !== favorite.join())
      return false
    revision = undefined
    return true
  }
  await fixture(
    narrow,
    (page, writes, activate) => save(page, writes, activate, reader, (v) => (revision = v)),
    permit,
  )
  const fresh = readerAccess()
  await fixture(narrow, (page, writes, activate) => verify(page, writes, activate, fresh), fresh.permit)
})
