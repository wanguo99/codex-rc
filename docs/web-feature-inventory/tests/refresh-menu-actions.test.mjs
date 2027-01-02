import { active, assert, button, component, emitted, field, fromProject, patch, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

const { allSessionActions, commonSessionActions } = await fromProject('tests/session-inspection.mjs')
const all = 'pin rename mute copyId search details plan goal children copyResume unarchive delete'.split(' ')
const modal = (p, name) => p.getByRole('dialog', { name, exact: true })
const compact = { holdVersions: () => true }

for (const mobile of [false, true]) {
  for (const archive of [false, true]) {
    test('常用按钮独立派发和返回，' + (mobile ? '手机' : '桌面') + (archive ? '归档' : '普通'), async () => {
      const personal = { revision: 3, settings: { sessionMenuActions: [...all] } }
      await workbench(
        async (ctx) => {
          const { page: p, menu, statusFilter, lifecycleWrites, commandWrites, preferences } = ctx
          const activate = (el) => (mobile ? el.tap() : el.click())
          const title = archive ? '归档样例' : '项目 A'
          const threadId = archive ? 'created-1' : 'shared'
          const target = archive ? 'west' : 'east'
          const origin = button(p, '当前会话更多操作')
          const open = async () => {
            await activate(origin)
            await menu.waitFor()
          }
          const shortcuts = commonSessionActions(menu)
          const run = (name) => activate(button(shortcuts, name))
          const calls = []
          p.on('request', (req) => {
            if (req.url().includes('/threads/' + threadId + '/details')) calls.push(req.method())
          })
          await p.evaluate(() => {
            window.copies = []
            Object.defineProperty(navigator, 'clipboard', {
              configurable: true,
              value: { writeText: async (value) => window.copies.push(value) },
            })
          })
          if (archive) await statusFilter.selectOption('archived')
          await ctx.open(title)
          await open()
          const upper = await allSessionActions(menu)
          const ids = (area) =>
            area.locator('[data-action]').evaluateAll((nodes) => nodes.map((node) => node.dataset.action))
          const shown = archive
            ? all.filter((id) => !['mute', 'plan', 'goal', 'children', 'copyResume'].includes(id))
            : all.filter((id) => id !== 'unarchive')
          // CHECK refresh-menu-filter-areas
          assert.deepEqual(await ids(shortcuts), shown)
          assert.deepEqual(await ids(upper), shown)
          assert.equal(await button(menu, '归档').count(), 0)
          await run('复制会话 ID')
          await menu.getByText('已复制会话 ID', { exact: true }).waitFor()
          // CHECK refresh-menu-short-copy
          assert.deepEqual(await p.evaluate(() => window.copies), [threadId])
          if (!archive) {
            const linux = "codex resume --remote 'unix:///fixture/runtime/remote socket.sock' shared"
            await activate(button(upper, '复制终端恢复命令'))
            await p.waitForFunction(() => window.copies.length === 2)
            // CHECK refresh-menu-all-command
            assert.equal(await p.evaluate(() => window.copies[1]), linux)
            await run('复制终端恢复命令')
            await p.waitForFunction(() => window.copies.length === 3)
            // CHECK refresh-menu-short-command
            assert.equal(await p.evaluate(() => window.copies[2]), linux)
            await p.route('**/targets/east/status', (r) =>
              r.fulfill({
                json: {
                  targetId: 'east',
                  binding: { targetId: 'east', sshPlatform: 'windows', socketPath: 'windows-default' },
                },
              }),
            )
            await run('复制终端恢复命令')
            await p.waitForFunction(() => window.copies.length === 4)
            // CHECK refresh-menu-short-command-windows
            assert.equal(await p.evaluate(() => window.copies[3]), 'codex resume --remote unix:// shared')
            for (const value of [true, false]) {
              const [response] = await Promise.all([
                p.waitForResponse((r) => r.url().endsWith('/appearance') && r.request().method() === 'PUT'),
                run('会话勿扰'),
              ])
              await tick(p)
              // CHECK refresh-menu-short-mute
              assert.equal(await button(shortcuts, '会话勿扰').getAttribute('aria-pressed'), String(value))
              assert.equal(await button(upper, '会话勿扰').getAttribute('aria-pressed'), String(value))
              assert.deepEqual(
                response.request().postDataJSON().settings.mutedSessions,
                value ? [{ target, threadId }] : [],
              )
              assert.deepEqual(personal.settings.sessionMenuActions, all)
            }
          }
          await run('查找消息')
          await gone(menu)
          const search = field(p, '查找已加载消息')
          await search.waitFor()
          // CHECK refresh-menu-short-search
          assert.ok(await search.isVisible())
          await activate(button(p, '关闭消息查找'))
          await gone(search)
          await open()
          await run('会话详情')
          const details = modal(p, '会话详情')
          await gone(menu)
          if (!archive)
            await p.waitForFunction(() => !document.querySelector('.thread-extra button:disabled'))
          await details.locator('.dialog-body > strong').waitFor()
          await tick(p)
          // CHECK refresh-menu-short-details
          assert.equal(await details.locator('.dialog-body > strong').innerText(), title)
          assert.equal(await button(details, '目标/子会话').getAttribute('aria-pressed'), 'true')
          assert.deepEqual(calls, archive ? [] : ['GET'])
          await activate(button(details, '关闭会话详情'))
          await gone(details)
          await open()
          for (const [name, caption] of [
            ['重命名', '重命名会话'],
            ...(archive ? [['恢复归档', '恢复归档']] : []),
            ['永久删除', '永久删除会话'],
          ]) {
            if (name === '永久删除') {
              // CHECK refresh-menu-danger
              assert.ok(await button(shortcuts, name).evaluate((el) => el.matches('.menu-danger')))
            }
            await run(name)
            const dialog = modal(p, caption)
            await dialog.waitFor()
            // CHECK refresh-menu-short-manage
            assert.ok(await dialog.isVisible())
            if (name === '重命名') assert.equal(await field(dialog, '新名称').inputValue(), title)
            if (name === '恢复归档') assert.match(await dialog.innerText(), /不会自动开始任务/)
            if (name === '永久删除') assert.match(await dialog.innerText(), /不可撤销/)
            await activate(button(dialog, '取消'))
            await menu.waitFor()
            // CHECK refresh-menu-short-return
            assert.ok(await button(shortcuts, name).isEnabled())
            assert.equal(await button(menu, '展开全部操作').count(), Number(!mobile))
            assert.deepEqual(lifecycleWrites, [])
          }
          for (const value of [true, false]) {
            await run(value ? '置顶会话' : '取消置顶')
            await gone(menu)
            await p.locator('.thread-entry.pinned').waitFor({ state: value ? 'attached' : 'detached' })
            // CHECK refresh-menu-short-pin
            assert.deepEqual(preferences[target].data.pins, value ? [threadId] : [])
            assert.deepEqual(preferences[archive ? 'east' : 'west'].data.pins, [])
            if (value) await open()
          }
          // CHECK refresh-menu-no-start
          assert.deepEqual(commandWrites, [])
          assert.deepEqual(lifecycleWrites, [])
        },
        { ...compact, ...(mobile ? phone : {}), personal },
        (ctx) => {
          if (archive)
            ctx.created.push({ target: 'west', archived: true, thread: ctx.row('created-1', '归档样例') })
        },
      )
    })
  }
}

test('桌面常用查找及详情可从键盘独立打开，关闭时恢复标题栏焦点', async () => {
  const personal = { revision: 1, settings: { sessionMenuActions: ['details', 'search'] } }
  await workbench(
    async ({ page: p, open, menu }) => {
      await open()
      const anchor = button(p, '当前会话更多操作')
      const common = commonSessionActions(menu)
      for (const key of ['Enter', 'Space']) {
        await anchor.click()
        await button(common, '查找消息').press(key)
        await gone(menu)
        const input = field(p, '查找已加载消息')
        await active(input)
        // CHECK refresh-menu-short-search-key
        assert.ok(await input.isVisible())
        await input.press('Escape')
        await active(anchor)
        await anchor.click()
        await button(common, '会话详情').press(key)
        await gone(menu)
        const close = button(p, '关闭会话详情')
        await active(close)
        // CHECK refresh-menu-short-details-key
        assert.ok(await close.isVisible())
        await close.press('Escape')
        await active(anchor)
      }
    },
    { ...compact, personal },
  )
})

test('两区按资格和作用域裁剪，菜单项目不足五项、空常用和状态锁定分别检查', async (t) => {
  const p = await component(t)
  await p.evaluate(async (order) => {
    await window.mount(
      'workspace/SessionManagement.vue',
      {
        thread: { title: '目录样例', attached: false },
        environment: '演示',
        archived: true,
        mobile: false,
        actions: [],
        busy: false,
        pending: [],
        notice: '',
        error: '',
        canCopy: false,
        canInspect: false,
        settingsReady: false,
        settingsBusy: false,
        settingsError: '',
        muted: false,
        order,
        favorites: [
          'goal',
          'pin',
          'mute',
          'copyResume',
          'details',
          'children',
          'delete',
          'rename',
          'unarchive',
          'plan',
        ],
        saveMenu: async () => false,
      },
      {},
      ['action', 'pin', 'copyId', 'copyResume', 'mute', 'inspect'],
    )
  }, all)
  const menu = modal(p, '会话管理')
  const actions = menu.locator('.all-actions')
  const common = commonSessionActions(menu)
  await menu.waitFor()
  // CHECK refresh-menu-empty-filtered
  assert.match(await common.innerText(), /本会话暂无可用的常用操作/)
  assert.equal(await actions.locator('[data-action]').count(), 1)
  assert.ok(await button(actions, '复制会话 ID').isDisabled())
  assert.ok(await button(menu, '编辑常用操作').isDisabled())
  await patch(p, { archived: false, canInspect: true, favorites: [] })
  // CHECK refresh-menu-empty-edit
  assert.match(await common.innerText(), /点「编辑」添加常用操作/)
  assert.equal(await actions.locator('[data-action]').count(), 4)
  await patch(p, { canInspect: false, canCopy: true })
  // CHECK refresh-menu-limited
  assert.equal(await actions.locator('[data-action]').count(), 3)
  assert.equal(await button(actions, '展开全部操作').count(), 0)
  assert.ok(await button(actions, '会话勿扰').isDisabled())
  const prefs = { pinned: false, busy: true, notice: '当前连接临时保存' }
  await patch(p, {
    preferences: prefs,
    favorites: all,
    progress: {},
    settingsReady: true,
    settingsBusy: true,
    actions: [
      { kind: 'rename', enabled: true },
      { kind: 'delete', enabled: false },
    ],
  })
  const allActions = await allSessionActions(menu)
  // CHECK refresh-menu-guard-specific
  assert.ok(await button(allActions, '置顶会话').isDisabled())
  assert.ok(await button(common, '会话勿扰').isDisabled())
  assert.ok(await button(menu, '排序全部操作').isDisabled())
  assert.ok(await button(common, '重命名').isEnabled())
  assert.ok(await button(common, '永久删除').isDisabled())
  assert.ok(await button(allActions, '工作计划').isEnabled())
  assert.equal((await button(menu, '任务目标').count()) + (await button(menu, '子智能体').count()), 0)
  assert.match(await menu.innerText(), /当前连接临时保存/)
  await patch(p, { busy: true, settingsBusy: false })
  // CHECK refresh-menu-guard-all
  assert.equal(await menu.locator('button[data-action]:enabled').count(), 0)
  assert.ok(await button(menu, '关闭会话管理').isDisabled())
  assert.ok(await button(menu, '收起全部操作').isEnabled())
  await button(common, '重命名').evaluate((el) =>
    el.dispatchEvent(new MouseEvent('click', { bubbles: true })),
  )
  assert.deepEqual(await emitted(p), [])
  await patch(p, { busy: false, pending: ['hold'], settingsError: '设置核对失败' })
  // CHECK refresh-menu-pending-guards
  assert.ok(await button(common, '重命名').isDisabled())
  assert.ok(await button(common, '会话勿扰').isEnabled())
  assert.ok(await button(allActions, '复制会话 ID').isEnabled())
  assert.match(await menu.getByRole('alert').first().innerText(), /设置核对失败/)
  await patch(p, { pending: [], canCopy: false })
  assert.ok(await button(common, '复制终端恢复命令').isDisabled())
  assert.ok(await button(allActions, '复制会话 ID').isDisabled())
})
