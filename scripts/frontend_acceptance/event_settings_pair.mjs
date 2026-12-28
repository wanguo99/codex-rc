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
const appearance = api + 'appearance',
  channels = api + 'notifications'
const kinds = ['approval', 'question', 'complete', 'failure']
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)
const python = mode === 'python'
async function device(touch, visit) {
  let expected
  await fixture(
    touch,
    async (page, writes, activate) => {
      const panel = page.getByRole('dialog', { name: '系统设置', exact: true })
      const rail = button(page, '系统设置')
      const tab = (name) => panel.getByRole('tab', { name, exact: true })
      const ok = panel.getByRole('status').filter({ hasText: '已保存' })
      const action = button(panel, '保存设置')
      const notify = tab('通知')
      const follow = panel.getByRole('switch', { name: '系统推送跟随交互弹窗范围' })
      const box = (id) => panel.locator('input[type=checkbox][value="' + id + '"]')
      const chosen = () =>
        panel
          .getByRole('tabpanel', { name: '通知', exact: true })
          .locator('input[type=checkbox][value]:checked')
          .evaluateAll((elements) => elements.map((el) => el.value))
      const wait = (url = appearance, method = 'GET') =>
        page.waitForResponse((r) => r.url() === url && r.request().method() === method)
      let opens = 0,
        loads = 0
      const chunk = (url) =>
        url.origin === origin && /^\/assets\/SettingsDialog-[^/]+\.js$/.test(url.pathname)
      page.on('request', (req) => {
        if (chunk(new URL(req.url()))) loads++
      })
      await page.goto(origin)
      const initial = wait()
      const user = await login(page, 'admin', password, activate)
      const verify = async (r) => {
        assert.ok((await r.request().headerValue('x-rc-device')) === user.deviceId)
        return r
      }
      assert.equal((await (await verify(await initial)).json()).revision, 0)
      const open = async () => {
        const first = !opens++
        if (touch) await activate(button(page, '展开导航侧栏'))
        const held = Promise.withResolvers()
        if (first) {
          assert.equal(loads, 0)
          await page.route(chunk, async (route) => {
            await held.promise
            await route.fallback()
          })
        }
        const read = wait()
        try {
          if (touch) await activate(rail)
          else {
            await rail.focus()
            await rail.press('Enter')
          }
          const res = await verify(await read)
          assert.ok(res.ok())
          if (first) {
            if (!loads) await page.waitForRequest((req) => chunk(new URL(req.url())))
            check(
              'W24-733',
              loads === 1 && !(await panel.count()),
              '初开前未请求设置模块。仅暂缓同源模块交付，独立 H015 已完成，面板尚未挂载',
            )
          }
          const view = await res.json()
          held.resolve()
          await tab('外观').waitFor()
          if (!touch)
            assert.ok(
              (await rail.getAttribute('aria-current')) === 'page' &&
                (await rail.getAttribute('aria-expanded')) === 'true' &&
                (await rail.getAttribute('aria-haspopup')) === 'dialog',
            )
          return view
        } finally {
          held.resolve()
        }
      }
      const close = async () => {
        await activate(button(panel, '关闭设置'))
        await panel.waitFor({ state: 'detached' })
        if (!touch && opens === 1)
          check(
            'W24-206',
            (await rail.getAttribute('aria-expanded')) === 'false' &&
              !(await rail.getAttribute('aria-current')),
            '键盘 Enter 打开真实设置，侧栏显示当前页、对话框及已展开。关闭后取消展开和当前项',
          )
      }
      const selected = async (el) =>
        el.evaluate(
          (node) =>
            node.getAttribute('aria-selected') === 'true' &&
            node.tabIndex === 0 &&
            !!document.getElementById(node.getAttribute('aria-controls'))?.getClientRects().length,
        )
      const wrap = async () => {
        for (const [start, end, key, id] of [
          ['外观', '更新', 'ArrowUp', 'W24-033'],
          ['更新', '外观', 'ArrowDown', 'W24-034'],
        ]) {
          await tab(start).press(key)
          check(
            id,
            (await selected(tab(end))) &&
              (await tab(end).evaluate((node) => document.activeElement === node)) &&
              (await tab(start).getAttribute('tabindex')) === '-1',
            key + ' 从' + start + '回绕到' + end + '，定位真实可见的关联页和焦点，旧标签不可 Tab 直达',
          )
        }
      }
      const show = async (first) => {
        const [r] = await Promise.all([wait(channels), activate(notify)])
        await verify(r)
        assert.ok(r.ok() && (r.headers()['x-rc-stub'] === 'true') === !python)
        await button(panel, python ? '开启推送' : '重新读取').waitFor()
        if (first)
          check(
            touch ? 'W24-031' : 'W24-025',
            (await selected(notify)) &&
              (await panel.locator('[role=tab][tabindex="0"]').count()) === 1 &&
              (await follow.isVisible()) &&
              (await box('approval').isVisible()),
            (touch ? '竖向标签轻点' : '桌面点击') +
              '通知后只有当前标签可 Tab 直达，显示对应面板与账号选项。' +
              (python ? '设备状态已读。' : '设备状态占位只可重读。'),
          )
      }
      const save = async (revision) => {
        expected = { revision, selected: await chosen(), follow: await follow.isChecked() }
        const prior = writes.length
        const [r] = await Promise.all([wait(appearance, 'PUT'), activate(action)])
        await verify(r)
        assert.ok(!expected && writes.length === prior + 1)
        if (r.ok()) {
          await ok.waitFor()
          return r.json()
        }
        const conflict = r.status() === 409
        await panel
          .getByRole('alert')
          .filter({ hasText: conflict ? '其他设备已修改设置' : '个人设置未确认保存' })
          .waitFor()
        assert.ok((conflict || r.status() === 422) && !(await ok.count()) && writes.length === prior + 1)
        return { status: r.status() }
      }
      await visit({
        page,
        panel,
        activate,
        tab,
        open,
        close,
        wrap,
        show,
        box,
        follow,
        chosen,
        save,
        wait,
        user,
        verify,
      })
      assert.ok(writes.every((p) => p === auth + 'login' || p === appearance))
    },
    (req) => {
      if (!expected || req.url() !== appearance || req.method() !== 'PUT') return false
      const { revision, settings } = req.postDataJSON()
      const ok =
        revision === expected.revision &&
        same(settings.notifications, expected.selected) &&
        settings.pushFollowsPopup === expected.follow &&
        !settings.mutedSessions.length
      expected = null
      return ok
    },
  )
}
async function run(a, b) {
  assert.ok(a.user.user.id === b.user.user.id && a.user.deviceId !== b.user.deviceId)
  assert.equal((await a.open()).revision, 0)
  assert.equal((await b.open()).revision, 0)
  await a.wrap()
  await a.show(true)
  await b.show(true)
  assert.ok(same(await a.chosen(), kinds) && !(await a.follow.isChecked()))
  await a.activate(a.box('question'))
  await a.activate(a.box('failure'))
  await a.activate(a.follow)
  const subset = ['approval', 'complete']
  await a.activate(a.tab('外观'))
  await a.show()
  check(
    'W24-334',
    same(await a.chosen(), subset) && (await a.follow.isChecked()),
    '切到外观再返回，真实 H038 重新读取，本机面板重建，账号类型和跟随草稿仍保留',
  )
  const first = await a.save(0)
  const review = () =>
    b
      .wait()
      .then(b.verify)
      .then((r) => r.json())
  if (python) {
    await b.activate(b.box('approval'))
    const [stale, current] = await Promise.all([b.save(0), review()])
    check(
      'W24-340',
      stale.status === 409 &&
        current.revision === 1 &&
        same(current.settings.notifications, subset) &&
        current.settings.pushFollowsPopup &&
        !same(await b.chosen(), subset),
      'B 仍提交打开时的修订零，真实 409 和重开提醒，未提示成功。H015 回读 A 的设置，B 旧草稿没有覆盖',
    )
    await b.close()
    const stored = await b.open()
    await b.show()
    check(
      'W24-337',
      first.revision === 1 &&
        same(first.settings.notifications, subset) &&
        same(stored.settings.notifications, subset) &&
        same(await b.chosen(), subset),
      '明确保存待审批与任务完成，另一设备重开时 H015 与实际复选框一致',
    )
    check(
      'W24-339',
      first.settings.pushFollowsPopup && stored.settings.pushFollowsPopup && (await b.follow.isChecked()),
      'H016 真实提交 pushFollowsPopup，另一设备 H015 与页面开关一致。不外推到实际投递',
    )
  } else {
    check(
      'W24-337.blocked',
      first.status === 422 && same(await a.chosen(), subset),
      'Rust H016 拒绝完整列表，保留原编辑，不误报成功',
    )
    check(
      'W24-339.blocked',
      first.status === 422 && (await a.follow.isChecked()),
      '跟随开关拒绝后保留草稿，未宣称同步成功',
    )
  }
  for (const kind of await b.chosen()) await b.activate(b.box(kind))
  const empty = await b.save(python ? 1 : 0)
  await a.close()
  const last = await a.open()
  await a.show()
  check(
    python ? 'W24-338' : 'W24-338.blocked',
    python
      ? empty.revision === 2 &&
          same(empty.settings.notifications, []) &&
          same(last.settings.notifications, []) &&
          same(await a.chosen(), [])
      : empty.status === 422 &&
          last.revision === 0 &&
          same(await b.chosen(), []) &&
          same(await a.chosen(), kinds),
    python
      ? '实际保存空数组，另一设备读回且全部取消勾选。未运行实际设备的手动测试'
      : 'Rust 未保存空列表，B 保留空草稿，A 重新打开仍为默认项',
  )
}
await pair(() => device(false, (a) => device(true, (b) => run(a, b))))
