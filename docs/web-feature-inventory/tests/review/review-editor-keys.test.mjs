import { assert, button, focused, fromProject, test } from '../harness.mjs'
import { gone, phone, tick, workbench } from '../workbench.mjs'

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
const commonDefaults = ['plan', 'goal', 'children', 'copyResume']
const initial = ['rename', 'pin', 'mute']
const muted = [{ target: 'west', threadId: 'shared' }]
const prefs = () => ({
  revision: 4,
  settings: {
    sessionMenuActions: [...initial],
    sessionMenuOrder: [...initial, ...order.slice(3)],
    mutedSessions: [...muted],
  },
})
const area = (common) => (common ? '常用操作' : '全部操作')
const field = (common) => (common ? 'sessionMenuActions' : 'sessionMenuOrder')
const edit = (menu, common) => button(menu, common ? '编辑常用操作' : '排序全部操作')
const ids = (editor) =>
  editor.locator('li[data-action]').evaluateAll((nodes) => nodes.map((node) => node.dataset.action))
const title = (editor) => editor.getByRole('heading', { name: '全部操作', exact: true })
const grip = (editor, id) => button(editor, '排序' + labels[id])
const openMenu = async ({ page, menu, open }, mobile = false) => {
  await open()
  await button(page, '当前会话更多操作')[mobile ? 'tap' : 'click']()
  await menu.waitFor()
  return menu.locator('.session-menu-editor')
}
const observe = (page) => {
  const writes = []
  page.on('request', (req) => {
    if (req.method() === 'PUT' && req.url().endsWith('/api/v2/appearance')) writes.push(req.postDataJSON())
  })
  return writes
}

for (const common of [false, true]) {
  for (const method of ['Enter', 'Space', 'tap']) {
    test(area(common) + '从编辑入口到放弃、关闭和保存，分别使用 ' + method, async () => {
      const mobile = method === 'tap'
      const activate = (target) => (mobile ? target.tap() : target.press(method))
      const personal = prefs()
      const source = personal.settings[field(common)]
      const other = personal.settings[field(!common)]
      const revised = ['pin', 'rename', ...source.slice(2)]
      await workbench(
        async (ctx) => {
          const { page, menu } = ctx
          const editor = await openMenu(ctx, mobile)
          const writes = observe(page)
          const entry = edit(menu, common)
          const status = editor.getByRole('status')
          const start = async () => {
            await activate(entry)
            await editor.waitFor()
            await tick(page)
            return [
              await ids(editor),
              await editor.locator('.catalog button').count(),
              await editor.locator('.remove').count(),
              await focused(title(editor)),
              await menu.locator('.session-menu-body').evaluate((el) => el.scrollTop),
            ]
          }
          const move = async (direction) => {
            await activate(button(editor, direction + '重命名'))
            return [await ids(editor), await status.textContent(), await focused(grip(editor, 'rename'))]
          }
          const discard = async (target) => {
            await activate(target)
            await gone(editor)
            return [await menu.isVisible(), await focused(entry), personal.revision, writes.length]
          }
          const opened = [source, common ? 12 : 0, common ? initial.length : 0, true, 0]
          // CHECK review-editor-open
          assert.deepEqual(await start(), opened)
          // CHECK review-editor-down
          assert.deepEqual(await move('下移'), [revised, '重命名已移至第 2 项', true])
          // CHECK review-editor-up
          assert.deepEqual(await move('上移'), [source, '重命名已移至第 1 项', true])
          await activate(button(editor, '恢复默认'))
          // CHECK review-editor-defaults
          assert.deepEqual(await ids(editor), common ? commonDefaults : order)
          assert.equal(await status.textContent(), '已恢复' + area(common) + '的默认顺序')
          // CHECK review-editor-cancel
          assert.deepEqual(await discard(button(editor, '取消')), [true, true, 4, 0])
          assert.deepEqual(await start(), opened)
          await move('下移')
          // CHECK review-editor-close
          assert.deepEqual(await discard(button(menu, '关闭会话管理')), [true, true, 4, 0])
          assert.deepEqual(await start(), opened)
          await move('下移')
          await activate(button(editor, '保存'))
          await gone(editor)
          // CHECK review-editor-save
          assert.deepEqual([writes.length, writes[0].revision, personal.revision], [1, 4, 5])
          assert.deepEqual(writes[0].settings[field(common)], revised)
          assert.deepEqual(writes[0].settings[field(!common)], other)
          assert.deepEqual(writes[0].settings.mutedSessions, muted)
          assert.deepEqual(personal.settings[field(common)], revised)
          assert.equal(await focused(entry), true)
          assert.deepEqual([ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites], [[], [], []])
        },
        { ...(mobile ? phone : {}), personal },
      )
    })
  }
}

for (const key of ['Enter', 'Space']) {
  test('桌面用 ' + key + ' 逐项添加和移除十二种常用操作，保持候选可聚焦且不执行会话动作', async () => {
    const personal = prefs()
    personal.settings.sessionMenuActions = []
    await workbench(
      async (ctx) => {
        const { page, menu } = ctx
        const editor = await openMenu(ctx)
        const writes = observe(page)
        await edit(menu, true).press(key)
        await editor.waitFor()
        const count = editor.locator('h3 span')
        const status = editor.getByRole('status')
        const selected = []
        for (const id of order) {
          const label = labels[id]
          const candidate = button(editor, '添加' + label)
          assert.equal(await candidate.getAttribute('aria-disabled'), 'false')
          await candidate.press(key)
          selected.push(id)
          // CHECK review-editor-add
          assert.deepEqual(await ids(editor), selected, key + ' 添加' + label)
          assert.equal(await status.textContent(), '已添加' + label)
          assert.equal(await count.textContent(), String(selected.length))
          assert.equal(await candidate.getAttribute('aria-disabled'), 'true')
          assert.equal(await focused(candidate), true)
          await page.keyboard.press(key)
          // CHECK review-editor-add-again
          assert.deepEqual(await ids(editor), selected, key + ' 再次添加' + label)
          assert.equal(await count.textContent(), String(selected.length))
        }
        for (const id of ['rename', 'delete', ...order.filter((x) => x !== 'rename' && x !== 'delete')]) {
          const index = selected.indexOf(id)
          const label = labels[id]
          await button(editor, '移除' + label).press(key)
          selected.splice(index, 1)
          const next = selected[Math.min(index, selected.length - 1)]
          // CHECK review-editor-remove
          assert.deepEqual(await ids(editor), selected, key + ' 移除' + label)
          assert.equal(await status.textContent(), '已移除' + label)
          assert.equal(await count.textContent(), String(selected.length))
          assert.equal(await button(editor, '添加' + label).getAttribute('aria-disabled'), 'false')
          assert.equal(await focused(next ? grip(editor, next) : title(editor)), true)
        }
        await button(editor, '取消').press(key)
        await gone(editor)
        assert.deepEqual(personal.settings.sessionMenuActions, [])
        assert.deepEqual(personal.settings.sessionMenuOrder, prefs().settings.sessionMenuOrder)
        assert.deepEqual(writes, [])
        assert.deepEqual(
          [ctx.preferenceWrites, ctx.commandWrites, ctx.interactionWrites, ctx.lifecycleWrites],
          [[], [], [], []],
        )
      },
      { personal },
    )
  })
}

for (const common of [false, true]) {
  test(area(common) + '冲突会随草稿和修订变化解除，键盘循环跳过禁用保存，标题 Esc 放弃编辑', async () => {
    const personal = prefs()
    const source = personal.settings[field(common)]
    const local = ['pin', 'rename', 'mute', ...source.slice(3)]
    const remote = ['pin', 'mute', 'rename', ...source.slice(3)]
    await workbench(
      async (ctx) => {
        const { menu, page, controls } = ctx
        const editor = await openMenu(ctx)
        const entry = edit(menu, common)
        const close = button(menu, '关闭会话管理')
        const save = button(editor, '保存')
        const cancel = button(editor, '取消')
        const notice = editor.getByRole('alert')
        const writes = observe(page)
        const sync = async (values) => {
          Object.assign(personal.settings, values)
          const read = page.waitForResponse(
            (r) => r.request().method() === 'GET' && r.url().endsWith('/api/v2/appearance'),
          )
          const revision = ++personal.revision
          controls.eventSocket.send(JSON.stringify({ type: 'mutes.changed', schemaVersion: 2, revision }))
          await (await read).finished()
          await tick(page)
        }
        const wrap = async (last) => {
          await last.press('Tab')
          // CHECK review-editor-tab
          assert.equal(await focused(close), true)
          await page.keyboard.press('Shift+Tab')
          // CHECK review-editor-backtab
          assert.equal(await focused(last), true)
        }
        const state = async () => [
          await ids(editor),
          await notice.count(),
          await save.isEnabled(),
          writes.length,
        ]
        await entry.press('Enter')
        await button(editor, '下移重命名').press('Space')
        await wrap(save)
        if (common) {
          await sync({ sessionMenuOrder: [...order].reverse() })
          assert.deepEqual(
            await editor.locator('.catalog button').allInnerTexts(),
            Object.values(labels).reverse(),
          )
          assert.deepEqual(await state(), [local, 0, true, 0])
        }
        await sync({ [field(common)]: remote })
        await notice.waitFor()
        assert.deepEqual(await state(), [local, 1, false, 0])
        await wrap(cancel)
        await button(editor, '下移重命名').press('Enter')
        // CHECK review-editor-match
        assert.deepEqual(await state(), [remote, 0, true, 0])
        await button(editor, '上移重命名').press('Space')
        // CHECK review-editor-relock
        assert.deepEqual(await state(), [local, 1, false, 0])
        await sync({ [field(common)]: source })
        await gone(notice)
        // CHECK review-editor-rollback
        assert.deepEqual(await state(), [local, 0, true, 0])
        await close.press('Escape')
        await gone(editor)
        // CHECK review-editor-header-escape
        assert.deepEqual([await menu.isVisible(), await focused(entry), writes.length], [true, true, 0])
        await entry.press('Space')
        await editor.waitFor()
        assert.deepEqual(await ids(editor), source)
      },
      { personal },
    )
  })
}

for (const touch of [false, true]) {
  test(touch ? '手机触摸两区手柄实拖同一项' : '桌面鼠标拖动两区手柄期间忽略方向键', async () => {
    const personal = prefs()
    await workbench(
      async (ctx) => {
        const { menu, page } = ctx
        const editor = await openMenu(ctx, touch)
        const writes = observe(page)
        for (const common of [false, true]) {
          await edit(menu, common).click()
          const source = personal.settings[field(common)]
          const selected = grip(editor, 'pin')
          await selected.evaluate((el) => el.scrollIntoView({ block: 'center' }))
          await tick(page)
          const box = await selected.boundingBox()
          const x = box.x + box.width / 2
          const y = box.y + box.height / 2
          const pitch = (await grip(editor, 'mute').boundingBox()).y - box.y
          await selected.evaluate((el) => {
            el.addEventListener('pointerdown', (e) => {
              el.dataset.pointer = e.pointerType
            })
          })
          if (touch) {
            const { touchDrag } = await fromProject('tests/workspace/touch.mjs')
            await (
              await touchDrag(page)
            )(selected, x, 0, pitch)
          } else {
            await page.mouse.move(x, y)
            await page.mouse.down()
            await page.mouse.move(x, y + pitch)
            await editor.locator('.dragging').waitFor()
            const controls = editor.locator('button:not(.grip)')
            const state = async () => [
              await ids(editor),
              await controls.evaluateAll((nodes) => nodes.every((el) => el.disabled)),
              await selected.isEnabled(),
              await editor.locator('li.dragging').getAttribute('data-action'),
              await editor.getByRole('status').textContent(),
            ]
            assert.equal(await focused(selected), true)
            await page.keyboard.press('ArrowUp')
            // CHECK review-editor-held-up
            assert.deepEqual(await state(), [source, true, true, 'pin', ''])
            await page.keyboard.press('ArrowDown')
            // CHECK review-editor-held-down
            assert.deepEqual(await state(), [source, true, true, 'pin', ''])
            await page.mouse.up()
          }
          await tick(page)
          // CHECK review-editor-gesture
          assert.equal(await selected.getAttribute('data-pointer'), touch ? 'touch' : 'mouse')
          assert.deepEqual(await ids(editor), ['rename', 'mute', 'pin', ...source.slice(3)])
          assert.equal(await editor.getByRole('status').textContent(), '置顶会话已移至第 3 项')
          assert.equal(await editor.locator('.dragging').count(), 0)
          assert.equal(await focused(selected), true)
          assert.equal(await button(editor, '保存').isEnabled(), true)
          assert.deepEqual(writes, [])
          // Isolate the captured gesture from the next touch on the footer.
          await selected.press('Escape')
          await gone(editor)
        }
        assert.deepEqual(personal, prefs())
      },
      { ...(touch ? phone : {}), personal },
    )
  })
}

for (const common of [false, true]) {
  test(area(common) + '未确认的草稿可继续调整，显式重试只提交新的顺序', async () => {
    const personal = prefs()
    const source = personal.settings[field(common)]
    const first = ['pin', 'rename', 'mute', ...source.slice(3)]
    const last = ['pin', 'mute', 'rename', ...source.slice(3)]
    await workbench(
      async (ctx) => {
        const { page, menu } = ctx
        const editor = await openMenu(ctx)
        const entry = edit(menu, common)
        const save = button(editor, '保存')
        const down = button(editor, '下移重命名')
        await entry.press('Enter')
        await down.press('Enter')
        const methods = []
        const writes = observe(page)
        await page.route('**/api/v2/appearance', (route) => {
          const method = route.request().method()
          methods.push(method)
          if (method === 'PUT' && methods.length === 1) return route.abort()
          return route.fallback()
        })
        await save.press('Space')
        await editor.getByRole('alert').filter({ hasText: '菜单未确认保存' }).waitFor()
        await down.press('Space')
        // CHECK review-editor-after-failure
        assert.deepEqual([methods, await ids(editor), await save.isEnabled()], [['PUT', 'GET'], last, true])
        assert.deepEqual(personal, prefs())
        await save.press('Enter')
        await gone(editor)
        // CHECK review-editor-retry
        assert.deepEqual(methods, ['PUT', 'GET', 'PUT'])
        assert.deepEqual(
          writes.map((v) => [v.revision, v.settings[field(common)]]),
          [
            [4, first],
            [4, last],
          ],
        )
        assert.deepEqual(personal.settings[field(common)], last)
        assert.equal(personal.revision, 5)
        assert.equal(await focused(entry), true)
        assert.equal(await menu.getByRole('alert').count(), 0)
      },
      { personal },
    )
  })
}
