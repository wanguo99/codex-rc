import { assert, button, field, test } from '../harness.mjs'
import { gone, phone, tick, workbench } from '../workbench.mjs'

const initial = ['项目 A', '项目 B', '辅助项目']
const moved = ['项目 B', '项目 A', '辅助项目']
const changed = '会话列表已变化，请重新拖动。'
const readOnly = 'west · 当前设备仅同步查看。'
const sort = (p) => field(p, '会话排序')
const row = (ctx, name) => ctx.sessionRow(name).locator('.thread-row')
const titles = (p) => p.locator('.thread-list .thread-entry .session-title-text').allTextContents()
const writes = (ctx) => [ctx.preferenceWrites.length, ctx.sessionOrderWrites.length]

function setup({ b, versions }) {
  b.lastInputAt = 20
  for (const target of ['east', 'west']) versions[target].preferencesRevision = 0
}

async function ready(ctx) {
  await ctx.page.locator('.thread-row.row-reorderable').nth(2).waitFor()
  assert.deepEqual(await titles(ctx.page), initial)
  assert.equal(await sort(ctx.page).inputValue(), 'recent')
}

function readBack(p, target) {
  return p.waitForResponse(
    (r) => r.url().endsWith('/targets/' + target + '/preferences') && r.request().method() === 'GET',
    { timeout: 12000 },
  )
}

async function notify(ctx, targets) {
  const reads = targets.map((target) => readBack(ctx.page, target))
  for (const target of targets) ctx.versions[target].preferencesRevision++
  ctx.publish()
  const responses = await Promise.all(reads)
  for (const r of responses) assert.equal(r.status(), 200)
  await tick(ctx.page)
  return Promise.all(responses.map((r) => r.json()))
}

test('只读账户仍显示置顶，收回标记时不影响另一目标的同号会话', () =>
  workbench(
    async (ctx) => {
      const { page: p, preferences, sessionRow, open, menu } = ctx
      await p.getByText(readOnly, { exact: true }).waitFor()
      const west = row(ctx, '项目 B')
      const east = row(ctx, '项目 A')
      const hint = async (item) => [
        await item.getAttribute('title'),
        await item.getAttribute('aria-description'),
      ]
      // CHECK order-view-pin
      assert.deepEqual(await hint(west), ['已置顶', '已置顶'])
      assert.deepEqual(await titles(p), moved)
      assert.equal(await east.getAttribute('title'), null)
      assert.equal(await p.locator('.thread-entry.pinned .row-reorderable').count(), 0)
      await sessionRow('项目 B').locator('.row-more').click()
      // CHECK order-view-disabled
      assert.ok(await button(sessionRow('项目 B'), '取消置顶').isDisabled())
      await sessionRow('项目 B').locator('.row-more').click()
      await open('项目 B')
      await button(p, '当前会话更多操作').click()
      await menu.waitFor()
      assert.equal(await menu.locator('[data-action="pin"]').count(), 0)
      await p.keyboard.press('Escape')
      await gone(menu)
      preferences.west.data.pins = []
      preferences.west.revision++
      await notify(ctx, ['west'])
      await gone(p.locator('.thread-entry.pinned'))
      // CHECK order-view-unpin
      assert.deepEqual(await hint(west), [null, null])
      assert.equal(await east.getAttribute('title'), null)
      assert.deepEqual(await titles(p), initial)
      assert.deepEqual(writes(ctx), [0, 0])
    },
    {},
    (ctx) => {
      setup(ctx)
      ctx.preferences.west.writable = false
      ctx.preferences.west.data.pins = [ctx.b.id]
    },
  ))

async function hoverSecond(ctx) {
  const p = ctx.page
  const from = await row(ctx, '项目 A').boundingBox()
  const to = await row(ctx, '项目 B').boundingBox()
  await p.mouse.move(from.x + 50, from.y + from.height / 2)
  await p.mouse.down()
  await p.mouse.move(from.x + 50, to.y + to.height / 2, { steps: 5 })
  const slot = p.locator('.thread-list .session-dragging[data-drag-slot]')
  await slot.waitFor()
  assert.equal(await slot.locator('.session-title-text').textContent(), '项目 A')
  assert.equal(await slot.evaluate((n) => n.style.order), '1')
  return slot
}

for (const outside of [false, true]) {
  test(
    outside ? '移出落点后目标变为只读，释放不误报列表变化' : '停留在原落点时目标变为只读，释放提示重新拖动',
    () =>
      workbench(
        async (ctx) => {
          const { page: p, preferences } = ctx
          await ready(ctx)
          const slot = await hoverSecond(ctx)
          if (outside) {
            await p.mouse.move(p.viewportSize().width - 40, 300)
            // CHECK order-drop-outside
            assert.equal(await slot.evaluate((n) => n.style.order), '0')
          }
          preferences.west.writable = false
          await notify(ctx, ['west'])
          await p.getByText(readOnly, { exact: true }).waitFor()
          assert.equal(await p.locator('.thread-list .thread-row.row-reorderable').count(), 2)
          assert.equal(await ctx.sessionRow('项目 B').locator('.row-reorderable').count(), 0)
          assert.ok(await slot.isVisible())
          await p.mouse.up()
          await gone(p.locator('.drag-preview'))
          await tick(p)
          if (outside) {
            // CHECK order-drop-quiet
            assert.equal(await p.getByText(changed, { exact: true }).count(), 0)
          } else {
            // CHECK order-drop-changed
            assert.equal(await p.locator('.toast').textContent(), changed)
          }
          assert.deepEqual(await titles(p), initial)
          assert.equal(await sort(p).inputValue(), 'recent')
          assert.equal(await p.locator('.thread-list [data-drag-slot], .thread-entry.selected').count(), 0)
          assert.deepEqual(writes(ctx), [0, 0])
        },
        {},
        setup,
      ),
  )
}

for (const account of ['west', 'east']) {
  test('冲突后只有' + (account === 'west' ? '首个' : '第二个') + '目标切换账号', () =>
    workbench(
      async (ctx) => {
        const { page: p, preferences, sessionOrderWrites } = ctx
        await ready(ctx)
        const switched = 'c'.repeat(64)
        preferences[account].scope = switched
        const [conflict, first, second] = await Promise.all([
          p.waitForResponse('**/session-order'),
          readBack(p, 'west'),
          readBack(p, 'east'),
          row(ctx, '项目 A').press('ArrowDown'),
        ])
        assert.equal(conflict.status(), 409)
        assert.deepEqual(
          sessionOrderWrites[0].targets.map((item) => item.targetId),
          ['west', 'east'],
        )
        assert.deepEqual(
          await Promise.all([first, second].map(async (r) => (await r.json()).scope === switched)),
          [account === 'west', account === 'east'],
        )
        await p.waitForFunction(() => document.querySelector('[aria-label="会话排序"]').value === 'recent')
        await tick(p)
        const notices = p.getByRole('status').filter({ hasText: '其他设备已更新偏好' })
        if (account === 'west') {
          // CHECK order-first-switched
          assert.equal(await notices.count(), 0)
        } else {
          // CHECK order-second-switched
          assert.deepEqual(await notices.allTextContents(), [
            'west · 其他设备已更新偏好，已刷新，请重新应用本次修改。',
          ])
        }
        assert.deepEqual(await titles(p), initial)
        assert.deepEqual(writes(ctx), [0, 1])
      },
      {},
      setup,
    ),
  )
}

async function touchMove(ctx) {
  const p = ctx.page
  const driver = await p.context().newCDPSession(p)
  const from = await row(ctx, '项目 A').locator('.thread-text').boundingBox()
  const to = await row(ctx, '项目 B').boundingBox()
  const x = from.x + 15
  const touch = (type, y) =>
    driver.send('Input.dispatchTouchEvent', { type, touchPoints: y ? [{ x, y }] : [] })
  await touch('touchStart', from.y + 10)
  await p.locator('.session-dragging').waitFor()
  await touch('touchMove', to.y + to.height - 10)
  await p.waitForFunction(() => document.querySelector('[data-drag-slot]')?.style.order === '1')
  await touch('touchEnd')
  await driver.detach()
}

for (const touch of [false, true]) {
  test(touch ? '手机长按重排，桌面保留最近输入排序' : '桌面按键重排，手机保留最早输入排序', () =>
    workbench(
      async (receiver) => {
        const p = receiver.page
        await ready(receiver)
        const mode = touch ? 'recent' : 'oldest'
        const expected = touch ? initial : initial.toReversed()
        if (!touch) await sort(p).selectOption(mode)
        assert.deepEqual(await titles(p), expected)
        // 两页分别使用隔离夹具。发送页实际保存后，把模拟服务端的新快照交给接收页并发布版本事件。
        await workbench(
          async (sender) => {
            await ready(sender)
            const [saved] = await Promise.all([
              sender.page.waitForResponse('**/session-order'),
              touch ? touchMove(sender) : row(sender, '项目 A').press('ArrowDown'),
            ])
            assert.equal(saved.status(), 200)
            assert.deepEqual(writes(sender), [0, 1])
            const views = await saved.json()
            assert.deepEqual(
              views.map((v) => [v.targetId, v.manualRanks.shared]),
              [
                ['west', 0],
                ['east', 1],
              ],
            )
            for (const v of views) {
              const previous = receiver.preferences[v.targetId]
              assert.equal(v.scope, previous.scope)
              assert.equal(v.epoch, receiver.versions[v.targetId].epoch)
              assert.equal(v.revision, previous.revision + 1)
              receiver.preferences[v.targetId] = structuredClone(sender.preferences[v.targetId])
            }
            const received = await notify(receiver, ['west', 'east'])
            assert.deepEqual(received, views)
          },
          touch ? phone : {},
          setup,
        )
        if (touch) {
          // CHECK order-keep-recent
          assert.deepEqual([await sort(p).inputValue(), await titles(p)], ['recent', initial])
        } else {
          // CHECK order-keep-oldest
          assert.deepEqual([await sort(p).inputValue(), await titles(p)], ['oldest', initial.toReversed()])
        }
        await sort(p).selectOption('manual')
        // CHECK order-local-manual
        assert.deepEqual(await titles(p), moved)
        assert.deepEqual(writes(receiver), [0, 0])
      },
      touch ? {} : phone,
      setup,
    ),
  )
}
