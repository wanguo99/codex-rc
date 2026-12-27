import { test, assert, button, field } from './harness.mjs'
import { workbench, phone } from './workbench.mjs'

const modal = (p, name) => p.getByRole('dialog', { name, exact: true })
const desktop = { holdVersions: () => true }
const handset = { ...desktop, ...phone }
const prepare = (archive) => (ctx) =>
  ctx.created.push({ target: 'west', thread: ctx.row('created-1', '示例窗口'), archived: archive })

test('individual phone exits of the creation dialog do not create the named session', () =>
  workbench(async ({ page: p, lifecycleWrites }) => {
    const d = modal(p, '新建会话')
    for (const exit of ['close', 'outside']) {
      await button(p, '新建会话').tap()
      const name = field(d, '会话名（可选）')
      await name.fill('示例名称')
      if (exit === 'close') await button(d, '关闭新建会话').tap()
      else await p.touchscreen.tap(3, 3)
      // CHECK early-touch-create-close
      await d.waitFor({ state: 'detached' })
      assert.equal(lifecycleWrites.length, 0)
    }
  }, handset))

for (const archive of [false, true]) {
  test('touch management menus and explicit exits ' + (archive ? 'archived' : 'ordinary'), () =>
    workbench(
      async (ctx) => {
        const { page: p, menu, lifecycleWrites, sessionRow, statusFilter } = ctx
        await p.evaluate(() => {
          Object.defineProperty(navigator, 'clipboard', {
            configurable: true,
            value: {
              writeText: async (value) => {
                window.copied = value
              },
            },
          })
        })
        if (archive) await statusFilter.selectOption('archived')
        const entry = sessionRow('示例窗口')
        const rename = modal(p, '重命名会话')
        const deletion = modal(p, '永久删除会话')
        await entry.locator('.row-more').tap()
        await button(entry, '重命名').tap()
        // CHECK early-touch-quick-rename
        assert.equal(await field(rename, '新名称').inputValue(), '示例窗口')
        await button(rename, '取消').tap()
        await rename.waitFor({ state: 'detached' })
        if (!archive) {
          await entry.locator('.row-more').tap()
          await button(entry, '删除').tap()
          // CHECK early-touch-quick-delete
          await deletion.getByText(/不可撤销/).waitFor()
          await button(deletion, '取消').tap()
          await deletion.waitFor({ state: 'detached' })
        }
        await entry.locator('.thread-row').tap()
        const opener = button(p, '当前会话更多操作')
        await opener.tap()
        const group = menu.locator('.all-actions')
        const copy = button(group, '复制会话 ID')
        await copy.waitFor()
        // CHECK early-touch-collapse
        assert.equal(await button(group, '收起全部操作').count(), 0)
        await button(group, '永久删除').scrollIntoViewIfNeeded()
        // CHECK early-touch-expand
        assert.equal(await button(group, '展开全部操作').count(), 0)
        assert.equal(await copy.count(), 1)

        await copy.tap()
        await menu.getByText('已复制会话 ID', { exact: true }).waitFor()
        // CHECK early-touch-copy
        assert.equal(await p.evaluate(() => window.copied), 'created-1')
        if (!archive) {
          await button(group, '复制终端恢复命令').tap()
          await menu.getByText('已复制终端恢复命令', { exact: true }).waitFor()
          // CHECK early-touch-command
          assert.match(await p.evaluate(() => window.copied), /^codex resume .* created-1$/)
        }
        await button(menu, '关闭会话管理').tap()
        // CHECK early-touch-close
        await menu.waitFor({ state: 'detached' })
        await opener.tap()
        await menu.waitFor()
        await p.touchscreen.tap(3, 3)
        // CHECK early-touch-scrim
        assert.equal(await menu.isVisible(), true)
        assert.equal(await opener.isVisible(), true)

        const actions = archive ? [['恢复归档', modal(p, '恢复归档')]] : [['重命名', rename]]
        actions.push(['永久删除', deletion])
        for (const [action, target] of actions) {
          for (const exit of ['close', 'outside', 'cancel']) {
            await button(menu, action).tap()
            // CHECK early-touch-menu-action
            await target.waitFor()
            if (action === '重命名') await field(target, '新名称').fill('未保存名称')
            if (exit === 'close') await target.getByTitle('关闭', { exact: true }).tap()
            else if (exit === 'outside') {
              await p.touchscreen.tap(3, 3)
              if (action === '重命名') {
                // CHECK early-touch-keep-name
                assert.equal(await field(target, '新名称').inputValue(), '未保存名称')
                await button(target, '取消').tap()
              }
            } else await button(target, '取消').tap()
            await menu.waitFor()
            // CHECK early-touch-action-exit
            assert.equal(lifecycleWrites.length, 0)
          }
        }
        if (archive) {
          await button(menu, '恢复归档').tap()
          await button(modal(p, '恢复归档'), '恢复归档').tap()
          await modal(p, '恢复归档').waitFor({ state: 'detached' })
          // CHECK early-touch-unarchive
          assert.deepEqual(
            lifecycleWrites.map((v) => v.action),
            ['unarchive'],
          )
        } else {
          await button(menu, '重命名').tap()
          await field(rename, '新名称').fill('新名称')
          await button(rename, '重命名会话').tap()
          await rename.waitFor({ state: 'detached' })
          // CHECK early-touch-rename
          assert.deepEqual(
            lifecycleWrites.map((v) => v.action),
            ['rename'],
          )
          await opener.tap()
          await button(menu, '永久删除').tap()
          await button(deletion, '确认删除').tap()
          await deletion.waitFor({ state: 'detached' })
          // CHECK early-touch-remove
          assert.deepEqual(
            lifecycleWrites.map((v) => v.action),
            ['rename', 'delete'],
          )
        }
      },
      handset,
      prepare(archive),
      { expectedRows: archive ? 3 : 4 },
    ),
  )
}

test('mobile explicit create, lost response, read-only confirmation and older history restore', () =>
  workbench(async (ctx) => {
    const {
      page: p,
      controls,
      surfaceCreated,
      lifecycleWrites,
      commandWrites,
      showSessionList,
      sessionRow,
    } = ctx
    controls.loseCreation = true
    await button(p, '新建会话').tap()
    await field(p, '新建会话连接').selectOption('west')
    await button(p, '工作目录').tap()
    await button(p, '加载更多目录').tap()
    await p.getByRole('radio', { name: /west-page-two/ }).tap()
    await button(p, '选择此目录').tap()
    await button(p, '创建会话').tap()
    await p.getByText('操作结果待核对', { exact: true }).waitFor()
    // CHECK early-touch-create
    assert.equal(lifecycleWrites.length, 1)
    surfaceCreated(controls.pendingCreation)
    await button(p, '核对新建操作').tap()
    await p.getByRole('heading', { name: '空白会话 1', exact: true }).waitFor()
    // CHECK early-touch-create-review
    assert.equal(lifecycleWrites.length, 1)
    await showSessionList()
    await button(p, /加载更多会话/).tap()
    await sessionRow('历史项目').locator('.thread-row').tap()
    const restore = button(p, '恢复会话')
    await restore.waitFor()
    assert.equal(lifecycleWrites.length, 1)
    await restore.tap()
    await restore.waitFor({ state: 'detached' })
    // CHECK early-touch-restore
    assert.ok(lifecycleWrites[1].path.endsWith('/older-id/resume'))
    assert.equal(commandWrites.length, 0)
  }, handset))

test('phone batch preference buttons save only selected rows', () =>
  workbench(async ({ page: p, preferences, lifecycleWrites }) => {
    await button(p, '批量管理').tap()
    const select = field(p, '批量操作')
    for (const action of ['pin', 'unpin', 'seen']) {
      await select.selectOption(action)
      await field(p, '选择会话 项目 A').tap()
      const saved = p.waitForResponse(
        (r) => r.request().method() === 'PATCH' && r.url().includes('/east/preferences'),
      )
      await button(p, '确认（1）').tap()
      await saved
      await p.locator('.thread-entry input:checked').first().waitFor({ state: 'detached' })
      // CHECK early-touch-batch-preferences
      assert.equal(preferences.east.data.pins.includes('shared'), action === 'pin')
      if (action === 'seen') assert.ok('shared' in preferences.east.data.seen)
    }
    assert.equal(lifecycleWrites.length, 0)
  }, handset))

test('phone batch archive, restore and remove have separate confirmation targets', () =>
  workbench(
    async (ctx) => {
      const { page: p, lifecycleWrites, statusFilter, sessionRow } = ctx
      await button(p, '批量管理').tap()
      const select = field(p, '批量操作')
      const entry = sessionRow('示例窗口')
      for (const [action, title, filter] of [
        ['archive', '归档', 'all'],
        ['unarchive', '恢复归档', 'archived'],
        ['delete', '永久删除', 'all'],
      ]) {
        await statusFilter.selectOption(filter)
        await select.selectOption(action)
        await entry.locator('.thread-row').tap()
        await button(p, '确认' + title + ' 1 项').tap()
        await entry.waitFor({ state: 'detached' })
        // CHECK early-touch-batch-write
        assert.equal(lifecycleWrites.at(-1).action, action)
      }
      assert.equal(lifecycleWrites.length, 3)
    },
    handset,
    prepare(false),
    { expectedRows: 4 },
  ))
