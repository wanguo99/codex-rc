// Two real devices, an independent sign-in and an ordinary settings save.
// The initial device seeds two distinct ordered lists through its own H016.
// Neither the browser responses nor the change notification are synthesized.
import assert from 'node:assert/strict'
import { isDeepStrictEqual as same } from 'node:util'
import { api, button, check, fixture, login, narrow, origin, pair, password } from './registry_fixture.mjs'
import { reader, selectActive } from './plan_fixture.mjs'
import {
  openSessionMenu,
  commonSessionActions,
  allSessionActions,
} from '../../frontend/tests/session-inspection.mjs'

const endpoint = api + 'appearance'
const actions = ['goal', 'copyId', 'unarchive', 'plan', 'details']
const order = [
  'copyResume',
  'mute',
  'rename',
  'search',
  'goal',
  'details',
  'plan',
  'children',
  'pin',
  'copyId',
  'delete',
  'unarchive',
]
const expected = {
  sessionMenuOrder: narrow ? order.slice(4).concat(order.slice(0, 4)) : order,
  sessionMenuActions: narrow ? actions.toReversed() : actions,
}
const read = (page, method = 'GET') =>
  page.waitForResponse((r) => r.url() === endpoint && r.request().method() === method && r.status() === 200)
const verifyArrays = (settings) =>
  Object.entries(expected).every(([key, value]) => same(settings[key], value))
const allow = (q) =>
  reader.permit(q) ||
  (q.method() === 'PUT' && q.url() === endpoint && verifyArrays(q.postDataJSON().settings))
const puts = (writes) => writes.filter((url) => url === endpoint).length

async function menu(page) {
  const panel = await openSessionMenu(page)
  const keys = (root) =>
    root.locator('[data-action]').evaluateAll((list) => list.map((el) => el.dataset.action))
  const available = (items) => items.filter((item) => item !== 'unarchive')
  assert.deepEqual(await keys(await allSessionActions(panel)), available(expected.sessionMenuOrder))
  assert.deepEqual(await keys(commonSessionActions(panel)), available(expected.sessionMenuActions))
  await button(panel, '关闭会话管理').click()
  await panel.waitFor({ state: 'detached' })
}

async function start(page, activate, view) {
  const initial = read(page)
  const { deviceId } = await selectActive(page, activate)
  assert.deepEqual(await (await initial).json(), view)
  await menu(page)
  return deviceId
}

async function change(page, writes, activate, other, before) {
  const device = await start(page, activate, before)
  assert.notEqual(device, other.id)
  if (narrow) {
    await activate(button(page, '返回会话列表'))
    await activate(button(page, '展开导航侧栏'))
  }
  const [current] = await Promise.all([read(page), activate(button(page, '系统设置'))])
  assert.deepEqual(await current.json(), before)
  const panel = page.getByRole('dialog', { name: '系统设置' })
  await panel.getByRole('slider').fill('63')
  await activate(panel.getByRole('tab', { name: '交互', exact: true }))
  await panel.getByRole('combobox', { name: '手机会话左滑' }).selectOption('menu')
  const [saved, automatic] = await Promise.all([
    read(page, 'PUT'),
    read(other.page),
    activate(button(panel, '保存设置')),
  ])
  const body = saved.request().postDataJSON()
  const after = await saved.json()
  await panel.getByRole('status').filter({ hasText: '已保存' }).waitFor()
  check(
    'W24-098.write',
    puts(writes) === 1 &&
      (await saved.request().headerValue('x-rc-device')) === device &&
      body.revision === before.revision &&
      after.revision === body.revision + 1 &&
      body.settings.chatWidth === 63 &&
      body.settings.chatSwipeLeft === 'menu' &&
      body.settings.planStageOrder === 'unfinished' &&
      verifyArrays(body.settings) &&
      same(after.settings, { popupExceptions: [], ...body.settings }),
    '普通保存仅一笔，回执与两套非默认菜单、聊天宽度、左滑和阶段顺序一致',
  )
  check(
    'W24-098.peer',
    (await automatic.request().headerValue('x-rc-device')) === other.id &&
      other.events.at(-1) === after.revision &&
      same(await automatic.json(), after),
    '另一设备收到真实变更通知后自动读取同一修订，未打开设置或主动刷新',
  )
  const [fresh] = await Promise.all([read(page), page.reload()])
  assert.deepEqual(await fresh.json(), after)
  if (narrow)
    await activate(page.locator('.thread-entry').filter({ hasText: 'alpha current' }).locator('.thread-row'))
  await page.locator('.chat .transcript').getByText('alpha paired message', { exact: true }).waitFor()
  await menu(page)
  check('W24-098.reload', puts(writes) === 1, '刷新后两套菜单按钮顺序一致，没有重发')
  return [after, device]
}

await pair(() =>
  fixture(
    !narrow,
    async (page, writes, activate) => {
      const events = []
      page.on('websocket', (socket) => {
        if (new URL(socket.url()).pathname !== '/api/v2/events') return
        socket.on('framereceived', ({ payload }) => {
          const frame = JSON.parse(payload)
          if (frame.type === 'mutes.changed') events.push(frame.revision)
        })
      })
      await page.goto(origin)
      const [initial, { deviceId: id }] = await Promise.all([
        read(page),
        login(page, 'admin', password, activate),
      ])
      assert.deepEqual(await initial.json(), { revision: 0, settings: null })
      const settings = {
        theme: 'light',
        chatWidth: 90,
        statusFields: ['model'],
        renderAllMessages: false,
        autoInteractionPopup: true,
        terminalPasteEnter: false,
        confirmSystemPaste: true,
        planStageOrder: 'unfinished',
        chatSwipeLeft: 'plan',
        ...expected,
      }
      const view = await page.evaluate(
        async ({ url, id, settings }) => {
          const reply = await fetch(url, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json', 'X-RC-Device': id },
            redirect: 'error',
            body: JSON.stringify({ revision: 0, settings }),
          })
          if (reply.status !== 200) throw new Error('Expected menu seed')
          return reply.json()
        },
        { url: endpoint, id, settings },
      )
      check(
        'FE13.menus.seed',
        view.revision === 1 && verifyArrays(view.settings),
        '独立设备通过 H016 写入非默认常用与全部菜单',
      )
      let after, device
      await fixture(
        narrow,
        async (editor, logged, use) => {
          ;[after, device] = await change(editor, logged, use, { page, id, events }, view)
        },
        allow,
      )
      await fixture(
        !narrow,
        async (peer, logged, use) => {
          const signed = await start(peer, use, after)
          check(
            'W24-098.signIn',
            new Set([id, device, signed]).size === 3 && !puts(logged) && puts(writes) === 1,
            '独立设备重新登录后，两套菜单的顺序及修订一致，没有附加保存',
          )
        },
        reader.permit,
      )
    },
    allow,
  ),
)
