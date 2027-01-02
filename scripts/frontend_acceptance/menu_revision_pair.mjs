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

const endpoint = api + 'appearance'
const first = 'sessionMenuOrder',
  common = 'sessionMenuActions'
const same = (a, b) => Array.isArray(a) && Array.isArray(b) && a.join() === b.join()
const actions = (root) =>
  root.locator('[data-action]').evaluateAll((rows) => rows.map((r) => r.dataset.action))
const triggered = (page, method) =>
  page.waitForResponse((r) => r.url() === endpoint && r.request().method() === method)
function install(endpoint) {
  const native = window.fetch
  let fault
  window.prepare = (kind) => {
    fault = kind
  }
  const flow = (window.menuFlow = { puts: 0, reads: 0 })
  window.fetch = async (input, init) => {
    if (new URL(input, location.href).href !== endpoint) return native(input, init)
    if (init.method === 'GET') flow.reads++
    if (init.method !== 'PUT') return native(input, init)
    flow.puts++
    const kind = fault
    fault = null
    if (kind === 'before') throw new TypeError('Synthetic offline before delivery')
    if (kind === 'hold')
      await new Promise((resolve) => {
        window.sendOriginal = resolve
      })
    const answer = await native(input, init)
    if (kind === 'after' && answer.ok) {
      await answer.json()
      throw new TypeError('Synthetic acknowledgement loss')
    }
    return answer
  }
}
async function device(visit) {
  const reader = readerAccess()
  let expected
  const permit = (req) => {
    if (req.url() !== endpoint || req.method() !== 'PUT' || !expected) return reader.permit(req)
    const { revision, settings } = req.postDataJSON()
    const valid =
      revision === expected.revision &&
      same(settings[expected.key], expected.draft) &&
      !settings.mutedSessions.length
    expected = null
    return valid
  }
  await fixture(
    narrow,
    async (page, writes, activate) => {
      const events = []
      page.on('websocket', (socket) =>
        socket.on('framereceived', ({ payload }) => {
          const frame = JSON.parse(payload)
          if (frame.type === 'mutes.changed' && frame.schemaVersion === 2) events.push(frame.revision)
        }),
      )
      await page.goto(origin)
      const list = page.waitForResponse(api + 'targets')
      const personal = triggered(page, 'GET')
      const user = await login(page, 'admin', password, activate)
      assert.equal((await (await personal).json()).revision, 0)
      const [target] = (await (await list).json()).items
      const base = api + 'targets/' + encodeURIComponent(target.id)
      const row = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha current', { exact: true }) })
      const thread = await row.getAttribute('data-thread-id')
      reader.select(base, thread)
      await activate(row.locator('.thread-row'))
      await page.getByLabel('会话消息输入', { exact: true }).waitFor()
      await activate(button(page, '当前会话更多操作'))
      const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
      const editor = menu.locator('.session-menu-editor')
      const field = (key) => button(menu, key === first ? '排序全部操作' : '编辑常用操作')
      const save = button(editor, '保存')
      const error = editor.getByRole('alert')
      const selected = () => actions(editor.locator('ol'))
      const edit = async (key) => {
        await activate(field(key))
        await editor.waitFor()
        return selected()
      }
      const item = (name) => activate(button(editor, name))
      const count = () => page.evaluate(() => ({ ...window.menuFlow }))
      const write = async (key, revision, kind = '') => {
        const draft = await selected()
        assert.ok(draft.length)
        expected = kind === 'before' ? null : { key, draft, revision }
        await page.evaluate((value) => window.prepare(value), kind)
        await activate(save)
      }
      const reread = async () => (await triggered(page, 'GET')).json()
      const response = async () => {
        const result = await triggered(page, 'PUT')
        assert.equal(await result.request().headerValue('x-rc-device'), user.deviceId)
        return {
          sent: result.request().postDataJSON(),
          status: result.status(),
          view: result.ok() ? await result.json() : null,
        }
      }
      await page.evaluate(install, endpoint)
      await visit({
        page,
        user,
        thread,
        menu,
        editor,
        edit,
        item,
        activate,
        field,
        error,
        save,
        selected,
        write,
        count,
        response,
        reread,
        events,
      })
      assert.ok(
        !expected && writes.every((p) => p === auth + 'login' || p === endpoint || p.startsWith(base + '/')),
      )
    },
    permit,
  )
}
async function run(a, b) {
  assert.ok(a.thread === b.thread && a.user.deviceId !== b.user.deviceId && a.user.user.id === b.user.user.id)
  const original = await a.edit(first)
  await a.item('下移置顶会话')
  const reordered = await a.selected()
  assert.deepEqual(reordered, [original[1], original[0], ...original.slice(2)])
  const initial = await b.edit(common)
  await b.item('添加恢复归档')
  const draft = await b.selected()
  const before = await b.count()
  const unchanged = b.reread()
  await b.write(common, 0, 'before')
  assert.equal((await unchanged).revision, 0)
  await b.error.waitFor()
  const refused = await b.count()
  check(
    'W07-291',
    refused.puts === before.puts + 1 && refused.reads === before.reads + 1,
    '在独立浏览器使第一次菜单保存调用在发出前失败。真实 H015 仅复核一次，原修订不变，没有自动重发',
  )
  check(
    'W07-295',
    same(await b.selected(), draft) &&
      (await b.save.isEnabled()) &&
      (await b.error.innerText()).includes('菜单未确认保存'),
    '仍为原始设置时显示菜单未确认保存，恢复保存按钮并保留当前草稿',
  )
  await b.item('添加复制会话 ID')
  const desired = [...initial, 'unarchive', 'copyId']
  const python = mode === 'python'
  const heard = python ? a.reread() : b.reread()
  const [one, readback] = await Promise.all([b.response(), heard, b.write(common, 0)])
  const entry = async (d, key) => {
    const link = d.field(key)
    await link.waitFor()
    return link.evaluate((el) => el === document.activeElement)
  }
  if (!python) {
    await b.error.waitFor()
    const [denied, after] = await Promise.all([a.response(), a.reread(), a.write(first, 0)])
    await a.error.waitFor()
    for (const [id, reply, review, device, value] of [
      [narrow ? 'W07-384' : 'W07-250', one, readback, b, desired],
      [narrow ? 'W07-377' : 'W07-237', denied, after, a, reordered],
    ]) {
      check(
        id + '.blocked',
        reply.status === 422 &&
          review.revision === 0 &&
          same(await device.selected(), value) &&
          (await device.save.isEnabled()) &&
          (await device.error.isVisible()),
        'Rust 拒绝包含完整布局的 H016，H015 仍为初始修订，编辑器报错、保留当前草稿，没有显示成功',
      )
    }
    return
  }
  check(
    narrow ? 'W07-384' : 'W07-250',
    one.status === 200 &&
      one.view.revision === 1 &&
      same(one.sent.settings[common], desired) &&
      same(one.sent.settings[first], original) &&
      same(one.view.settings[common], desired) &&
      (await entry(b, common)),
    '常用区保存修改后的完整草稿，全部操作仍为原顺序，真实 H016 确认后焦点回到常用区编辑按钮',
  )
  check(
    'W07-399',
    refused.puts + 1 === (await b.count()).puts &&
      same(one.sent.settings[common], draft.concat('copyId')) &&
      !(await b.error.count()),
    '初次保存中断后继续编辑，只有再次明确点击才发送修改后的草稿，确认后错误消失',
  )
  const visible = b.menu.getByRole('region', { name: '常用操作', exact: true })
  const filtered = await actions(visible)
  const refreshed = b.reread()
  const [two, received] = await Promise.all([a.response(), refreshed, a.write(first, 1)])
  check(
    narrow ? 'W07-377' : 'W07-237',
    two.status === 200 &&
      two.view.revision === 2 &&
      same(two.view.settings[first], reordered) &&
      (await entry(a, first)),
    '全部操作交换头两项，服务确认有序列表，焦点回到本区排序按钮',
  )
  check(
    'W07-286',
    a.events.includes(1) &&
      readback.revision === 1 &&
      same(two.sent.settings[common], desired) &&
      same(two.view.settings[common], desired) &&
      two.sent.revision === 1 &&
      !('listWidth' in two.sent.settings),
    '设备 A 正在编辑全部操作时设备 B 修改常用区，A 收到新修订并按其提交，保留另一组最新列表且无本机宽度',
  )
  const order = b.menu.getByRole('region', { name: '全部操作', exact: true })
  await order.locator(`[data-action="${reordered[0]}"]:first-child`).waitFor()
  check(
    'W07-283',
    b.events.includes(2) &&
      received.revision === 2 &&
      same(received.settings[first], reordered) &&
      (await actions(order))[0] === reordered[0] &&
      same(await actions(visible), filtered) &&
      (await b.page.evaluate(() => history.state.codexRcOpenSession.threadId)) === b.thread,
    '真实 E08 推送更高修订，设备 B 重新读取 H015 更新已打开菜单中的操作顺序，保留常用区和原会话',
  )
  const start = await a.edit(common)
  const second = await b.edit(common)
  check(
    'W07-282',
    !filtered.includes('unarchive') &&
      filtered.includes('copyId') &&
      same(start, desired) &&
      same(second, desired),
    '普通会话隐藏恢复归档操作，重新编辑时两台设备读到完整已存配置',
  )
  await a.item('移除任务目标')
  const local = await a.selected()
  await b.item('移除复制会话 ID')
  const stale = a.response()
  await a.write(common, 2, 'hold')
  await a.page.waitForFunction(() => !!window.sendOriginal)
  const [remote] = await Promise.all([b.response(), b.write(common, 2)])
  assert.equal(remote.view.revision, 3)
  await a.page.evaluate(() => window.sendOriginal())
  const rejected = await stale
  await a.error.filter({ hasText: '已在其他页面更改' }).waitFor()
  check(
    'W07-293',
    rejected.status === 409 &&
      same(rejected.sent.settings[common], local) &&
      same(await a.selected(), local) &&
      (await a.save.isDisabled()) &&
      (await a.count()).puts === 2,
    'A 仅延迟提交原修订，B 已修改同一区。服务真实 409 后 A 显示冲突，保留草稿且阻止覆盖',
  )
  await b.edit(common)
  await b.item('添加复制会话 ID')
  const [four, restored] = await Promise.all([b.response(), a.reread(), b.write(common, 3)])
  await a.error.filter({ hasText: '已在其他页面更改' }).waitFor({ state: 'hidden' })
  check(
    'W07-397',
    a.events.includes(4) &&
      four.view.revision === 4 &&
      same(restored.settings[common], start) &&
      same(await a.selected(), local) &&
      (await a.save.isEnabled()) &&
      (await a.count()).puts === 2,
    'B 改回初始顺序，A 按更新后的修订恢复保存并保留本地编辑，没有自动提交',
  )
  const [five, checked] = await Promise.all([a.response(), a.reread(), a.write(common, 4, 'after')])
  check(
    'W07-292',
    five.status === 200 &&
      five.view.revision === 5 &&
      checked.revision === 5 &&
      same(checked.settings[common], local) &&
      (await entry(a, common)) &&
      (await a.count()).puts === 3,
    'A 明确重试，真实提交后仅浏览器中断交付。H015 按完整顺序确认并恢复按钮焦点，未重发 PUT',
  )
}
await pair(() => device((a) => device((b) => run(a, b))))
