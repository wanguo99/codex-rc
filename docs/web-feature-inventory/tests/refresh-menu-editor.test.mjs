import { active, assert, button, focused, test } from './harness.mjs'
import { gone, phone, swipe, tick, workbench } from './workbench.mjs'

const labels = {
  pin: '置顶会话',
  rename: '重命名',
  mute: '会话勿扰',
  copyId: '复制会话 ID',
  search: '查找消息',
  details: '会话详情',
  plan: '工作计划',
  goal: '任务目标',
  children: '子智能体',
  copyResume: '复制终端恢复命令',
  unarchive: '恢复归档',
  delete: '永久删除',
}
const order = Object.keys(labels)
const defaults = ['plan', 'goal', 'children', 'copyResume']
const ids = (root) => root.locator('li[data-action]').evaluateAll((rows) => rows.map((r) => r.dataset.action))
const edit = (menu, common = true) => button(menu, common ? '编辑常用操作' : '排序全部操作')
const heading = (editor) => editor.getByRole('heading', { name: '全部操作', exact: true })
const grip = (editor, id) => button(editor, '排序' + labels[id])
const empty = () => ({
  revision: 2,
  settings: { sessionMenuActions: [], sessionMenuOrder: [...order].reverse() },
})
const open = async ({ page: p, open, menu }, mobile = false) => {
  await open()
  await button(p, '当前会话更多操作')[mobile ? 'tap' : 'click']()
  await menu.waitFor()
  return menu.locator('.session-menu-editor')
}

for (const mobile of [false, true]) {
  test('常用编辑器逐项添加、去重和移除，' + (mobile ? '手机轻点' : '桌面点击'), async () => {
    const personal = empty()
    await workbench(
      async (ctx) => {
        const { page: p, menu, lifecycleWrites, commandWrites } = ctx
        const activate = (locator) => (mobile ? locator.tap() : locator.click())
        const editor = await open(ctx, mobile)
        const body = menu.locator('.session-menu-body')
        await body.evaluate((el) => (el.scrollTop = el.scrollHeight))
        await activate(edit(menu))
        await editor.waitFor()
        const notice = editor.getByRole('status')
        await active(heading(editor))
        // CHECK refresh-menu-edit-start
        assert.equal(await body.evaluate((el) => el.scrollTop), 0)
        assert.equal(await editor.locator('.catalog button').count(), 12)
        assert.deepEqual(
          await editor.locator('.catalog button').allInnerTexts(),
          Object.values(labels).reverse(),
        )
        assert.match(await editor.innerText(), /还没有常用操作/)
        const selected = []
        for (const [id, label] of Object.entries(labels)) {
          const add = button(editor, '添加' + label)
          assert.equal(await add.getAttribute('aria-disabled'), 'false')
          await activate(add)
          selected.push(id)
          // CHECK refresh-menu-edit-add
          assert.deepEqual(await ids(editor), selected)
          assert.equal(await notice.textContent(), '已添加' + label)
          assert.equal(await add.getAttribute('aria-disabled'), 'true')
          assert.equal(await editor.locator('h3 span').textContent(), String(selected.length))
          await add.evaluate((el) => el.click())
          // CHECK refresh-menu-edit-repeat
          assert.deepEqual(await ids(editor), selected)
        }
        for (const id of ['rename', 'delete', ...order.filter((id) => id !== 'rename' && id !== 'delete')]) {
          const i = selected.indexOf(id)
          const label = labels[id]
          await activate(button(editor, '移除' + label))
          selected.splice(i, 1)
          // CHECK refresh-menu-edit-remove
          assert.deepEqual(await ids(editor), selected)
          assert.equal(await notice.textContent(), '已移除' + label)
          assert.equal(await button(editor, '添加' + label).getAttribute('aria-disabled'), 'false')
          const neighbor = selected[Math.min(i, selected.length - 1)]
          // CHECK refresh-menu-edit-remove-focus
          assert.ok(await focused(neighbor ? grip(editor, neighbor) : heading(editor)))
        }
        await activate(button(editor, '恢复默认'))
        // CHECK refresh-menu-edit-restore-common
        assert.deepEqual(await ids(editor), defaults)
        assert.equal(await notice.textContent(), '已恢复常用操作的默认顺序')
        await activate(button(editor, '取消'))
        await gone(editor)
        await active(edit(menu))
        // CHECK refresh-menu-edit-cancel-common
        assert.deepEqual(personal, empty())
        assert.match(await menu.innerText(), /点「编辑」添加常用操作/)
        assert.deepEqual(lifecycleWrites, [])
        assert.deepEqual(commandWrites, [])
        assert.equal(await p.locator('.session-layers').count(), 1)
      },
      { ...(mobile ? phone : {}), personal },
    )
  })
}

for (const common of [false, true]) {
  const area = common ? '常用操作' : '全部操作'
  test(area + '的两种移动按钮、手柄方向键、边界和状态播报', async () => {
    const personal = { revision: 1, settings: { sessionMenuActions: [...order] } }
    await workbench(
      async (ctx) => {
        const { menu } = ctx
        const editor = await open(ctx)
        const trigger = edit(menu, common)
        await trigger.click()
        await editor.waitFor()
        await active(heading(editor))
        const status = editor.getByRole('status')
        const row = grip(editor, 'pin')
        // CHECK refresh-menu-order-heading
        assert.equal(await editor.locator('.catalog').count(), Number(common))
        assert.equal(await editor.locator('button.remove').count(), common ? 12 : 0)
        assert.deepEqual(await ids(editor), order)
        assert.equal(await row.getAttribute('aria-keyshortcuts'), 'ArrowUp ArrowDown')
        const down = button(editor, '下移置顶会话')
        const up = button(editor, '上移置顶会话')
        // CHECK refresh-menu-order-edges
        assert.ok(await up.isDisabled())
        assert.ok(await button(editor, '下移永久删除').isDisabled())
        await row.press('ArrowUp')
        await grip(editor, 'delete').press('ArrowDown')
        assert.deepEqual(await ids(editor), order)
        const two = ['rename', 'pin', ...order.slice(2)]
        await down.click()
        // CHECK refresh-menu-order-down
        assert.deepEqual(await ids(editor), two)
        assert.equal(await status.textContent(), '置顶会话已移至第 2 项')
        await active(row)
        await up.click()
        // CHECK refresh-menu-order-up
        assert.deepEqual(await ids(editor), order)
        assert.equal(await status.textContent(), '置顶会话已移至第 1 项')
        await active(row)
        await row.press('ArrowDown')
        // CHECK refresh-menu-order-key-down
        assert.deepEqual(await ids(editor), two)
        await active(row)
        await row.press('ArrowUp')
        // CHECK refresh-menu-order-key-up
        assert.deepEqual(await ids(editor), order)
        await active(row)
        const swallowed = await row.evaluate(
          (el) => !el.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true })),
        )
        // CHECK refresh-menu-order-context
        assert.equal(swallowed, true)
        await row.press('Shift+ArrowDown')
        // CHECK refresh-menu-order-modified
        assert.deepEqual(await ids(editor), two)
        await button(editor, '恢复默认').click()
        // CHECK refresh-menu-order-defaults
        assert.equal(await status.textContent(), '已恢复' + area + '的默认顺序')
        assert.deepEqual(await ids(editor), common ? defaults : order)
        await button(editor, '取消').click()
        await gone(editor)
        // CHECK refresh-menu-order-cancel
        assert.ok(await focused(trigger))
        assert.equal(personal.revision, 1)
      },
      { personal },
    )
  })
}

for (const mobile of [false, true]) {
  test('编辑时关闭只丢弃草稿，焦点回到原区，' + (mobile ? '含标题及正文手势' : '含桌面遮罩'), async () => {
    const personal = { revision: 8, settings: { sessionMenuActions: [...defaults] } }
    await workbench(
      async (ctx) => {
        const { menu, page: p } = ctx
        const editor = await open(ctx, mobile)
        const activate = (el) => (mobile ? el.tap() : el.click())
        for (const common of [false, true]) {
          const entry = edit(menu, common)
          for (const method of mobile ? ['Escape', 'close'] : ['Escape', 'close', 'overlay']) {
            await activate(entry)
            await editor.waitFor()
            const snapshot = common ? defaults : order
            assert.deepEqual(await ids(editor), snapshot)
            await activate(button(editor, '下移' + labels[snapshot[0]]))
            const altered = [snapshot[1], snapshot[0], ...snapshot.slice(2)]
            if (mobile) {
              await swipe(menu.locator('.dialog-header'), 60, 180)
              await tick(p)
              // CHECK refresh-menu-editor-header-swipe
              assert.equal(await p.locator('.workspace[data-swipe]').count(), 0)
              assert.deepEqual(await ids(editor), altered)
              await swipe(editor, 60, 180)
              await tick(p)
              // CHECK refresh-menu-editor-body-swipe
              assert.equal(await p.locator('.workspace[data-swipe]').count(), 0)
              assert.deepEqual(await ids(editor), altered)
            }
            if (method === 'Escape') {
              await grip(editor, snapshot[0]).press('Escape')
              // CHECK refresh-menu-editor-escape
              assert.ok(await entry.isVisible())
            } else if (method === 'close') {
              await activate(button(menu, '关闭会话管理'))
              // CHECK refresh-menu-editor-close
              assert.ok(await entry.isVisible())
            } else {
              await p.mouse.click(2, 2)
              // CHECK refresh-menu-editor-overlay
              assert.ok(await entry.isVisible())
            }
            await gone(editor)
            await active(entry)
            // CHECK refresh-menu-editor-return
            assert.equal(personal.revision, 8)
            assert.deepEqual(personal.settings, { sessionMenuActions: defaults })
          }
        }
      },
      { ...(mobile ? phone : {}), personal },
    )
  })
}

test('桌面缩放到手机后保留编辑草稿和展开状态，保存回到同一排序入口', async () => {
  const personal = { revision: 5, settings: { sessionMenuActions: ['rename'] } }
  await workbench(
    async (ctx) => {
      const { menu, page: p } = ctx
      const editor = await open(ctx)
      await button(menu, '展开全部操作').click()
      await edit(menu, false).click()
      await button(editor, '下移置顶会话').click()
      await p.setViewportSize(phone.viewport)
      await p.locator('.workspace.mobile-layout').waitFor()
      const revised = ['rename', 'pin', ...order.slice(2)]
      // CHECK refresh-menu-editor-resize
      assert.deepEqual(await ids(editor), revised)
      await button(editor, '保存').click()
      await gone(editor)
      // CHECK refresh-menu-editor-focus-save
      assert.ok(await focused(edit(menu, false)))
      assert.deepEqual(personal.settings.sessionMenuOrder, revised)
      assert.deepEqual(personal.settings.sessionMenuActions, ['rename'])
      assert.equal(await menu.locator('.menu-expand').count(), 0)
      await p.setViewportSize({ width: 1100, height: 770 })
      await p.locator('.workspace:not(.mobile-layout)').waitFor()
      // CHECK refresh-menu-preserve-expanded
      assert.equal(await button(menu, '收起全部操作').getAttribute('aria-expanded'), 'true')
      await button(menu, '关闭会话管理').click()
      await gone(menu)
      await button(p, '当前会话更多操作').click()
      await button(menu, '展开全部操作').waitFor()
      // CHECK refresh-menu-reopen-compact
      assert.deepEqual(
        await menu
          .locator('.all-actions [data-action]')
          .evaluateAll((rows) => rows.map((row) => row.dataset.action)),
        revised.slice(0, 4),
      )
    },
    { hasTouch: true, personal },
  )
})
