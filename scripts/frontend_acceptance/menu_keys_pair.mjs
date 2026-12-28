// Two disposable devices. Keep one editor open across concurrent appearance reads.
import assert from 'node:assert/strict'
import {
  api,
  auth,
  mode,
  origin,
  password,
  login,
  button,
  check,
  fixture,
  pair,
} from './registry_fixture.mjs'
import { readerAccess } from './reader_fixture.mjs'
const url = api + 'appearance'
const order = 'sessionMenuOrder',
  favorites = 'sessionMenuActions'
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)
const python = mode === 'python'
function install(path) {
  const network = window.fetch
  const gate = (window.gate = { attempts: 0 })
  window.fetch = async (input, init) => {
    if (new URL(input, location.href).href !== path) return network(input, init)
    if (init.method === 'PUT') {
      gate.attempts++
      if (gate.offline) {
        gate.offline = false
        throw new TypeError('Synthetic preflight loss')
      }
    }
    const reply = await network(input, init)
    if (init.method === 'GET' && reply.ok) {
      if (gate.invalid) {
        gate.invalid = false
        await reply.json()
        return Response.json({ revision: -1 })
      }
      if (gate.wait) {
        gate.wait = false
        await reply.clone().json()
        await new Promise((resolve) => {
          gate.release = resolve
        })
      }
    }
    return reply
  }
}
async function device(visit) {
  const access = readerAccess()
  let expected
  await fixture(
    false,
    async (page, writes, activate) => {
      const read = () => page.waitForResponse((r) => r.url() === url && r.request().method() === 'GET')
      const reply = () => page.waitForResponse((r) => r.url() === url && r.request().method() === 'PUT')
      await page.goto(origin)
      const first = read(),
        targets = page.waitForResponse(api + 'targets')
      const { deviceId } = await login(page, 'admin', password, activate)
      assert.equal((await (await first).json()).revision, 0)
      const base = api + 'targets/' + encodeURIComponent((await (await targets).json()).items[0].id)
      const row = page
        .locator('.thread-entry')
        .filter({ has: page.getByText('alpha current', { exact: true }) })
      access.select(base, await row.getAttribute('data-thread-id'))
      await activate(row.locator('.thread-row'))
      await page.getByLabel('会话消息输入', { exact: true }).waitFor()
      await activate(button(page, '当前会话更多操作'))
      const menu = page.getByRole('dialog', { name: '会话管理', exact: true })
      const form = menu.locator('.session-menu-editor')
      const current = () =>
        form.locator('ol [data-action]').evaluateAll((rows) => rows.map((el) => el.dataset.action))
      const entry = (k) => button(menu, k === order ? '排序全部操作' : '编辑常用操作')
      const edit = async (k) => {
        await activate(entry(k))
        await form.locator('ol').waitFor({ state: 'attached' })
        return current()
      }
      const change = (name) => activate(button(form, name))
      const alert = form.getByRole('alert')
      const save = form.locator('footer .primary')
      const press = async (key) => {
        await save.focus()
        await save.press(key)
      }
      const send = async (k, revision, key) => {
        expected = { k, revision, value: await current() }
        await press(key)
      }
      const attempts = () => page.evaluate(() => window.gate.attempts)
      const count = () => writes.filter((p) => p === url).length
      const hold = () =>
        page.evaluate(() => {
          window.gate.wait = true
          window.gate.release = null
        })
      const wait = () => page.waitForFunction(() => !!window.gate.release)
      const resume = () => page.evaluate(() => window.gate.release())
      const response = async (k) => {
        const r = await reply()
        assert.equal(await r.request().headerValue('x-rc-device'), deviceId)
        const sent = r.request().postDataJSON()
        if (python) {
          const view = await r.json()
          assert.ok(r.ok() && view.revision === sent.revision + 1 && same(view.settings[k], sent.settings[k]))
          await entry(k).waitFor()
          assert.ok(await entry(k).evaluate((el) => document.activeElement === el))
          return sent.settings
        }
        await alert.waitFor()
        assert.equal(r.status(), 422)
        return sent.settings
      }
      const review = async () => {
        const r = await read()
        assert.ok(r.ok() && (await r.request().headerValue('x-rc-device')) === deviceId)
        return r.json()
      }
      await page.evaluate(install, url)
      await visit({
        page,
        menu,
        form,
        edit,
        current,
        change,
        alert,
        save,
        press,
        send,
        response,
        review,
        attempts,
        count,
        hold,
        wait,
        resume,
        deviceId,
      })
      assert.ok(
        !expected && writes.every((p) => p === auth + 'login' || p === url || p.startsWith(base + '/')),
      )
    },
    (r) => {
      if (!expected || r.url() !== url || r.method() !== 'PUT') return access.permit(r)
      const { revision, settings } = r.postDataJSON()
      const ok =
        revision === expected.revision &&
        same(settings[expected.k], expected.value) &&
        !settings.mutedSessions.length
      expected = null
      return ok
    },
  )
}
async function fail(a, invalid) {
  const draft = await a.current()
  const before = a.count()
  await a.page.evaluate((invalid) => {
    window.gate.offline = true
    window.gate.invalid = invalid
  }, invalid)
  const [view] = await Promise.all([a.review(), a.press('Enter')])
  await a.alert.filter({ hasText: invalid ? '个人设置同步失败' : '菜单未确认保存' }).waitFor()
  assert.ok((await a.save.isEnabled()) && same(await a.current(), draft) && a.count() === before)
  if (invalid)
    check(
      'W07-294',
      view.revision === (python ? 1 : 0),
      '菜单保存派发前受控失败，只有浏览器收到无效复核修订。真实 H015 仍为原值，提示同步失败、保留草稿且可重试',
    )
}
async function clear(b) {
  const remove = b.form.locator('ol button[aria-label^="移除"]')
  for (let remaining = await remove.count(); remaining > 0; remaining--) await remove.first().click()
  assert.equal((await b.current()).length, 0)
}
async function foreground(a, local, revision) {
  const [review] = await Promise.all([
    a.review(),
    a.page.evaluate(() => document.dispatchEvent(new Event('visibilitychange'))),
  ])
  await a.form.locator('footer .primary:enabled').waitFor()
  check(
    'W07-284',
    review.revision === revision &&
      same(await a.current(), local) &&
      (await a.save.isEnabled()) &&
      (await a.page.evaluate(() => !document.hidden)),
    '编辑中模拟可见前台事件，真实 H015 核对无冲突，保留本地草稿和可用保存键',
  )
}
async function run(a, b) {
  assert.notEqual(a.deviceId, b.deviceId)
  const initial = await a.edit(order)
  const original = await b.edit(favorites)
  const [submitted, rejected] = await Promise.all([
    a.response(order),
    !python && a.review(),
    a.send(order, 0, 'Enter'),
  ])
  const seen = python
    ? (await Promise.all([b.review(), b.page.evaluate(() => window.dispatchEvent(new Event('focus')))]))[0]
    : rejected
  const ok =
    same(submitted[order], initial) &&
    same(submitted[favorites], original) &&
    seen.revision === (python ? 1 : 0)
  check(
    python ? 'W07-279' : 'W07-279.blocked',
    ok && a.count() === 1,
    python
      ? '初始原样保存，H016 修订零和两个完整列表，另一设备 H015 确认新修订'
      : '初始完整保存真实拒绝 422，回读修订零，没有二次提交',
  )
  check(
    python ? 'W07-310' : 'W07-310.blocked',
    python ? ok : (await a.save.isEnabled()) && same(await a.current(), initial),
    python
      ? '全部操作保存键聚焦后按 Enter，一次真实写入并回到本区排序按钮'
      : '全部操作 Enter 被拒，草稿和按钮保留',
  )
  if (python) {
    assert.ok(same(await a.edit(order), initial))
    await a.hold()
    const [latest] = await Promise.all([
      a.review(),
      a.page.evaluate(() => window.dispatchEvent(new Event('focus'))),
    ])
    await a.wait()
    await a.save.click()
    assert.ok((await a.save.isDisabled()) && (await a.attempts()) === 1)
    await a.resume()
    const opener = button(a.menu, '排序全部操作')
    await opener.waitFor()
    check(
      'W07-280',
      latest.revision === 1 &&
        same(latest.settings[order], initial) &&
        same(latest.settings[favorites], original) &&
        !(await a.form.count()) &&
        (await opener.evaluate((el) => document.activeElement === el)) &&
        a.count() === 1 &&
        (await a.attempts()) === 1,
      '正修订与原草稿一致。点击保存先等真实 H015 完成，编辑器关闭并回焦原按钮，没有第二次 H016',
    )
    await a.edit(order)
  } else {
    check(
      'W07-280.blocked',
      seen.revision === 0 && (await a.alert.isVisible()) && a.count() === 1,
      'Rust 首次 H016 被拒绝，重读修订仍为零，不能进入正修订同值保存路径',
    )
  }
  await a.change('下移置顶会话')
  await fail(a, true)
  await fail(a, false)
  await a.change('下移置顶会话')
  const moved = await a.current()
  assert.ok(moved[2] === initial[0])
  await clear(b)
  if (python) await b.hold()
  const [next, reviewed] = await Promise.all([
    a.response(order),
    python ? b.review() : a.review(),
    a.send(order, python ? 1 : 0, 'Space'),
  ])
  check(
    python ? 'W07-311' : 'W07-311.blocked',
    same(next[order], moved) && a.count() === 2 && reviewed.revision === (python ? 2 : 0),
    python
      ? '全部操作按空格确认，真实新修订保持最新完整排序，按键只发一次且正确回焦'
      : '全部操作按空格后 422，原始修订未变，保留编辑',
  )
  check(
    python ? 'W07-398' : 'W07-398.blocked',
    (await a.attempts()) === 4 && (python ? !(await a.alert.count()) : same(await a.current(), moved)),
    python
      ? '复核失败和未确认后继续修改，只有再次按键时发送更新草稿并清除提示'
      : '修改后明确重试仍获真实拒绝，未清空本地编辑',
  )
  const saved = b.response(favorites),
    other = python ? a.review() : b.review()
  if (python) await b.wait()
  await b.send(favorites, python ? 2 : 0, 'Enter')
  if (python) {
    assert.ok((await b.save.isDisabled()) && (await b.attempts()) === 0)
    await b.resume()
  }
  const third = await saved,
    committed = await other
  check(
    python ? 'W07-322' : 'W07-322.blocked',
    b.count() === 1 && same(third[favorites], []) && committed.revision === (python ? 3 : 0),
    python ? '常用操作 Enter 只提交一次，确认后回焦本区按钮' : '常用操作 Enter 收到真实 422，仅复核，未误报',
  )
  if (!python) {
    check(
      'W07-281.blocked',
      same(await b.current(), []) && (await b.save.isEnabled()),
      '常用区提交空数组获 422，保留空草稿，不显示已保存',
    )
    await b.change('添加复制会话 ID')
    await Promise.all([b.response(favorites), b.review(), b.send(favorites, 0, 'Space')])
    check(
      'W07-323.blocked',
      b.count() === 2 && same(await b.current(), ['copyId']),
      '常用操作按空格提交修改后列表仍为 422，原样保留',
    )
    await foreground(a, moved, 0)
    return
  }
  check(
    'W24-146',
    (await b.attempts()) === 1 &&
      same(reviewed.settings[order], third[order]) &&
      same(third.mutedSessions, []) &&
      !('width' in third),
    '等待已有 H015 完成才派生更新。等待中写调用为零，携最新修订提交，保留另一区和空勿扰，不含布局宽度',
  )
  check(
    'W07-288',
    same(third[order], moved) &&
      same(committed.settings[order], moved) &&
      same(committed.settings[favorites], []),
    '常用区编辑期间全部区先改序，提交保留最新完整顺序，另一设备再读一致',
  )
  check(
    'W07-281',
    (await b.menu.getByText('点「编辑」添加常用操作。', { exact: true }).isVisible()) &&
      same(await b.edit(favorites), []),
    '真实 H016 明确保存空列表，菜单显示添加提示，再次编辑仍为空',
  )
  await b.change('添加复制会话 ID')
  const [four, remote] = await Promise.all([b.response(favorites), a.review(), b.send(favorites, 3, 'Space')])
  check(
    'W07-323',
    b.count() === 2 && same(four[favorites], ['copyId']) && same(remote.settings[favorites], ['copyId']),
    '常用操作空格仅写一次，另一设备确认新列表，保存后回焦编辑入口',
  )
  await a.edit(order)
  await a.change('下移置顶会话')
  const local = await a.current()
  await foreground(a, local, 4)
  await b.edit(order)
  await b.change('上移置顶会话')
  const prior = a.count()
  await a.hold()
  const [, fifth] = await Promise.all([b.response(order), a.review(), b.send(order, 4, 'Enter')])
  await a.wait()
  await a.press('Enter')
  assert.ok((await a.save.isDisabled()) && prior === a.count())
  const [confirmed] = await Promise.all([a.review(), a.resume()])
  const conflict = a.alert.filter({ hasText: '已在其他页面更改' })
  await conflict.waitFor()
  check(
    'W07-290',
    fifth.revision === 5 &&
      confirmed.revision === 5 &&
      prior === a.count() &&
      same(await a.current(), local) &&
      (await a.save.isDisabled()),
    '等待读取时发生同区修改，按键不提交，复核最新修订后草稿保留并禁用保存',
  )
  await b.edit(order)
  await b.change('下移置顶会话')
  const [, sixth] = await Promise.all([b.response(order), a.review(), b.send(order, 5, 'Enter')])
  await conflict.waitFor({ state: 'hidden' })
  check(
    'W07-394',
    sixth.revision === 6 &&
      same(sixth.settings[order], moved) &&
      same(await a.current(), local) &&
      (await a.save.isEnabled()) &&
      prior === a.count(),
    '远端全部操作改回最初顺序，冲突提示消失，保留本地排序并恢复保存，没有自动提交',
  )
}
await pair(() => device((a) => device((b) => run(a, b))))
