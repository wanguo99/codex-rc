import { assert, button, field, test } from '../harness.mjs'
import { phone, workbench } from '../workbench.mjs'
import { managed, openReady, slot, systemPaste, terminal } from '../terminal-fixture.mjs'

const desktop = { holdVersions: () => true }

async function clickCode(code) {
  await code.waitFor()
  await code.evaluate(() => window.getSelection().removeAllRanges())
  await code.click({ position: { x: 8, y: 7 } })
  return code.evaluate((node) => [
    getComputedStyle(node).userSelect,
    node.textContent,
    String(window.getSelection()),
  ])
}

test('批次编号和未决子项编号各自一击全选，已核对子项不再提供编号', () =>
  workbench(
    async ({ page: p }) => {
      const posts = []
      const receipt = (post) => ({
        targetId: 'west',
        epoch: 'west-epoch',
        action: 'archive',
        batchId: post.batchId,
        items: post.items.map((item, i) => ({
          ...item,
          state: i ? 'unknown' : 'pending',
          reviewed: i === 1,
        })),
      })
      await p.route('**/targets/west/batch', (r) => {
        posts.push(r.request().postDataJSON())
        return r.fulfill({ json: receipt(posts[0]) })
      })
      await p.route('**/targets/west/batches/*', (r) => r.fulfill({ json: receipt(posts[0]) }))
      await button(p, '批量管理').click()
      await field(p, '批量操作').selectOption('archive')
      for (const name of ['甲', '乙']) await field(p, '选择会话 ' + name).check()
      await button(p, '确认归档 2 项').click()
      const panel = p.getByRole('region', { name: '批量操作结果' })
      await panel.getByText(/已人工核对 1/).waitFor()
      const { batchId, items } = posts[0]
      const single = items[0].operationId
      assert.notEqual(single, batchId)
      // CHECK path-selection-batch
      assert.deepEqual(await clickCode(panel.locator(':scope > code')), ['all', batchId, batchId])
      assert.equal(await panel.locator('li code').count(), 1)
      // CHECK path-selection-item
      assert.deepEqual(await clickCode(panel.locator('li code')), ['all', single, single])
      assert.equal(posts.length, 1)
    },
    desktop,
    ({ created, row }) => {
      for (const [i, name] of ['甲', '乙'].entries()) {
        created.push({ target: 'west', thread: row('created-' + i, name) })
      }
    },
    { expectedRows: 5 },
  ))

test('恢复未决号点击后整段选取，未发出第二次恢复', () =>
  workbench(async ({ page: p, open, commandRecords }) => {
    await button(p, /加载更多会话/).click()
    await open('历史项目')
    const posts = []
    await p.route('**/threads/older-id/resume', (r) => {
      const { operationId } = r.request().postDataJSON()
      posts.push(operationId)
      commandRecords.push({
        action: 'resume',
        targetId: 'west',
        threadId: 'older-id',
        operationId,
        state: 'unknown',
        reviewed: false,
      })
      return r.abort()
    })
    await button(p, '恢复会话').click()
    await button(p, '核对恢复操作').waitFor()
    const selection = await clickCode(p.locator('.reader-lifecycle .receipt-id'))
    // CHECK path-selection-lifecycle
    assert.deepEqual(selection, ['all', posts[0], posts[0]])
    assert.equal(posts.length, 1)
  }, desktop))

test('命令回执未到时核对控件禁用，操作号仍能单独全选', () =>
  workbench(
    async ({ page: p, open }) => {
      const posts = []
      let release
      const wait = new Promise((resolve) => {
        release = resolve
      })
      await p.route('**/targets/east/threads/shared/interrupt', async (r) => {
        const { operationId } = r.request().postDataJSON()
        posts.push(operationId)
        await wait
        await r.fulfill({
          json: {
            targetId: 'east',
            threadId: 'shared',
            action: 'interrupt',
            operationId,
            state: 'rejected',
            reviewed: false,
          },
        })
      })
      await open()
      await button(p, '■ 停止').click()
      const composer = p.locator('.composer')
      try {
        await button(p, '确认停止').click()
        await composer.getByText(/正在等待操作回执/).waitFor()
        const selection = await clickCode(composer.locator('.receipt-id'))
        // CHECK path-selection-command
        assert.deepEqual(selection, ['all', posts[0], posts[0]])
        assert.ok(await button(composer, '核对操作').isDisabled())
        assert.equal(posts.length, 1)
      } finally {
        release()
      }
      await composer
        .getByRole('alert')
        .filter({ hasText: /未执行/ })
        .waitFor()
    },
    desktop,
    ({ a }) => Object.assign(a, { status: 'active', activeTurnId: 'fixture-active' }),
  ))

for (const touch of [false, true]) {
  test((touch ? '手机轻点' : '鼠标点击') + '审批摘要文字可展开，不要求点中右侧箭头', () =>
    workbench(
      async ({ page: p, updateAttention, interactionWrites }) => {
        updateAttention(true, 'synthetic-approval')
        const banner = p.locator('.interaction-banner-summary')
        const title = banner.locator('.interaction-banner-title')
        await title.waitFor()
        const spot = await title.evaluate((node) => {
          const box = node.getBoundingClientRect()
          const x = box.left + 5,
            y = box.top + box.height / 2
          const button = node.closest('.interaction-banner-summary').querySelector('button')
          return [x, y, x < button.getBoundingClientRect().left, document.elementFromPoint(x, y) === button]
        })
        assert.deepEqual(spot.slice(2), [true, true])
        if (touch) await p.touchscreen.tap(spot[0], spot[1])
        else await p.mouse.click(spot[0], spot[1])
        await p.locator('.interaction-dock .request-card').waitFor()
        const collapse = button(p, '收起交互面板')
        if (touch) {
          // CHECK path-selection-touch-title
          assert.equal(await collapse.getAttribute('aria-expanded'), 'true')
        } else {
          // CHECK path-selection-pointer-title
          assert.equal(await collapse.getAttribute('aria-expanded'), 'true')
        }
        assert.deepEqual(interactionWrites, [])
      },
      touch ? phone : {},
    ),
  )
}

test('会话内审批详情展开和收起时外层最大高度在三分之一与一半间切换', () =>
  workbench(
    async ({ page: p, updateAttention, interactionWrites }) => {
      updateAttention(true, 'synthetic-inline')
      await button(p, '快捷处理 项目 B').click()
      const region = p.locator('.reader-inline-interaction')
      const summary = region.locator('.request-approval-details summary')
      await summary.waitFor()
      const height = () => region.evaluate((node) => getComputedStyle(node).maxHeight)
      // CHECK path-selection-inline-default
      assert.equal(await height(), '33%')
      await summary.click()
      // CHECK path-selection-inline-open
      assert.equal(await height(), '50%')
      await summary.press('Space')
      // CHECK path-selection-inline-close
      assert.equal(await height(), '33%')
      assert.deepEqual(interactionWrites, [])
    },
    {},
    ({ page: p }) =>
      p.addInitScript(() =>
        localStorage.setItem('codex-rc.appearance.v1', JSON.stringify({ autoInteractionPopup: false })),
      ),
  ))

test('终端确认窗中可滚动核对多行预览，滚动不提交，取消后无输入', () =>
  terminal(async (ctx) => {
    const { p, panel, binary } = ctx
    await openReady(ctx)
    const content = Array.from({ length: 52 }, (_, i) => '第 ' + i + ' 行示例').join('\n')
    await systemPaste(panel.locator('.xterm-helper-textarea'), content)
    const dialog = panel.getByRole('dialog', { name: '确认粘贴' })
    const preview = dialog.locator('pre')
    await preview.hover()
    await p.mouse.wheel(0, 900)
    await p.waitForFunction(() => document.querySelector('.paste pre').scrollTop > 0)
    // CHECK path-selection-paste-wheel
    assert.deepEqual(
      await preview.evaluate((el) => [
        getComputedStyle(el).overflowY,
        el.textContent,
        el.clientHeight < el.scrollHeight,
      ]),
      ['auto', content, true],
    )
    assert.ok(await button(dialog, '原样发送').isVisible())
    await button(dialog, '取消').click()
    await dialog.waitFor({ state: 'hidden' })
    assert.deepEqual(binary, [])
  }))

test('设置分类栏和状态字段在横屏窄高度可分别滚动，页尾操作位置不变', () =>
  workbench(
    async ({ page: p }) => {
      await button(p, '展开导航侧栏').tap()
      await button(p, '系统设置').tap()
      const panel = p.getByRole('dialog', { name: '系统设置' })
      const tabs = panel.getByRole('tablist', { name: '系统设置分类' })
      await tabs.getByRole('tab', { name: '状态' }).tap()
      const fields = panel.getByRole('tabpanel', { name: '状态' })
      const save = button(panel, '保存设置')
      const top = (surface) => surface.evaluate((el) => el.scrollTop)
      await tabs.hover()
      await p.mouse.wheel(0, 500)
      await p.waitForFunction(() => {
        const tabs = document.querySelector('.settings-tabs')
        return tabs.scrollTop > 0 && tabs.scrollTop + tabs.clientHeight >= tabs.scrollHeight - 1
      })
      // CHECK path-selection-tab-wheel
      assert.equal(await top(fields), 0)
      const fixed = await save.boundingBox()
      const tabsOffset = await top(tabs)
      await fields.hover()
      await p.mouse.wheel(0, 500)
      await p.waitForFunction(() =>
        [...document.querySelectorAll('.appearance-group')].some((el) => el.scrollTop > 0),
      )
      // CHECK path-selection-field-wheel
      assert.equal(await top(tabs), tabsOffset)
      assert.ok((await top(fields)) > 0)
      assert.deepEqual(await save.boundingBox(), fixed)
      assert.equal(await fields.evaluate((el) => getComputedStyle(el).overscrollBehavior), 'contain')
      await button(panel, '关闭设置').tap()
    },
    { ...phone, terminal: true, viewport: { width: 844, height: 300 } },
  ))

test('四个终端槽位在短视口使用可滚动的清单，不会切换会话或发送刷新请求', () =>
  terminal(
    async ({ p, panel, header, openFrames, binary, messages }) => {
      await header.tap()
      await button(panel, '终端 1 管理').tap()
      const summary = panel.locator('.inventory summary')
      await summary.tap()
      const list = panel.locator('.inventory-rows')
      await list.locator('small').waitFor()
      const inspected = () => messages.filter((m) => m.type === 'inspect').length
      const before = inspected()
      await list.hover()
      await p.mouse.wheel(0, 650)
      await p.waitForFunction(() => document.querySelector('.inventory-rows').scrollTop > 0)
      // CHECK path-selection-slots-wheel
      assert.deepEqual(
        await list.evaluate((el) => [
          getComputedStyle(el).overflowY,
          el.querySelectorAll('div').length,
          el.clientHeight < el.scrollHeight,
        ]),
        ['auto', 4, true],
      )
      assert.equal(inspected(), before)
      assert.equal(openFrames().length, 1)
      assert.deepEqual(binary, [])
    },
    { ...phone, viewport: { width: 844, height: 390 } },
    (ws, f) => {
      if (f.type === 'open')
        managed(
          ws,
          1,
          [1, 2, 3, 4].map((n) => slot(n)),
        )
    },
  ))

test('桌面只读快照通过鼠标拖出部分选区，输入不会改动快照或进入终端', () =>
  terminal(async (ctx) => {
    const { panel, p, last, binary } = ctx
    await openReady(ctx)
    const sample = '0123456789-abcdefghijk'
    last().send(Buffer.from(sample))
    await panel.locator('.xterm-rows').filter({ hasText: sample }).waitFor()
    await panel.locator('.xterm-helper-textarea').focus()
    await p.keyboard.press('Control+Shift+C')
    const area = panel.getByLabel('终端输出', { exact: true })
    await area.waitFor()
    const box = await area.boundingBox()
    await p.mouse.move(box.x + 12, box.y + 18)
    await p.mouse.down()
    await p.mouse.move(box.x + 86, box.y + 18, { steps: 8 })
    await p.mouse.up()
    const start = await area.evaluate((el) => el.selectionStart)
    const end = await area.evaluate((el) => el.selectionEnd)
    // CHECK path-selection-terminal-drag
    assert.ok(end > start && end < sample.length)
    assert.deepEqual(
      await area.evaluate((el) => [
        el.readOnly,
        getComputedStyle(el).userSelect,
        el.value.slice(el.selectionStart, el.selectionEnd),
      ]),
      [true, 'text', sample.slice(start, end)],
    )
    await p.keyboard.press('x')
    assert.equal((await area.inputValue()).trim(), sample)
    assert.deepEqual(binary, [])
  }))
