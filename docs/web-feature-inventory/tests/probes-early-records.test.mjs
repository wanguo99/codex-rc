import { assert, button, field, fromProject, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

const fixed = { holdVersions: () => true }
const handset = { ...phone, ...fixed }
const modal = (p, name) => p.getByRole('dialog', { name, exact: true })
const history = (p) => modal(p, '会话操作记录')
const title = '结果待核对样例'
const prepare = (ctx) => ctx.created.push({ target: 'west', thread: ctx.row('batch-unknown', title) })
const rows = { expectedRows: 4 }
const getAfterTap = async (p, control, suffix) => {
  const [response] = await Promise.all([
    p.waitForResponse((r) => r.request().method() === 'GET' && r.url().includes('/targets/west/' + suffix)),
    control.tap(),
  ])
  assert.equal(response.status(), 200)
  return response.json()
}

test('desktop empty chat is mounted but hidden on phones, and vanishes when a thread is selected', () =>
  workbench(async ({ page: p, open, commandWrites, lifecycleWrites }) => {
    const empty = p.locator('.chat-empty').filter({ hasText: '你的远程工作台' })
    const scan = button(empty, '扫描活动会话')
    await scan.waitFor()
    assert.ok(await scan.isEnabled())
    await p.setViewportSize(phone.viewport)
    await p.locator('.workspace.mobile-layout').waitFor()
    // CHECK probes-early-mobile-empty
    assert.equal(await empty.count(), 1)
    assert.ok(await empty.isHidden())
    assert.equal(await empty.locator('button').count(), 1)
    assert.equal(await scan.count(), 0)
    await p.setViewportSize({ width: 1280, height: 820 })
    await scan.waitFor()
    await open()
    // CHECK probes-early-empty-selected
    assert.equal(
      await p
        .locator('.chat-empty')
        .filter({ hasText: /正在同步会话…|你的远程工作台/ })
        .count(),
      0,
    )
    assert.equal(commandWrites.length + lifecycleWrites.length, 0)
  }, fixed))

for (const mobile of [false, true]) {
  const choose = (control) => (mobile ? control.tap() : control.click())
  test('batch selection and an independent pending request coexist, mobile=' + mobile, () =>
    workbench(
      async (ctx) => {
        const { page: p, sessionRow, windowWrites, interactionWrites, lifecycleWrites, commandWrites } = ctx
        const close = button(p, '收起异步提问')
        await choose(close)
        await choose(button(p, '批量管理'))
        await field(p, '批量操作').selectOption('archive')
        const row = sessionRow('项目 A')
        const quick = button(row, '快捷处理 项目 A')
        const check = field(p, '选择会话 项目 A')
        await quick.waitFor()
        // Pending badges can arrive before the authoritative thread snapshot.
        await row.locator('input:disabled').waitFor()
        // CHECK probes-early-batch-pending-visible
        assert.equal(await row.locator('.terminal-summary,.row-more').count(), 0)
        assert.ok(await check.isDisabled())
        assert.ok(await quick.isEnabled())
        await choose(quick)
        const popup = p.locator('.interaction-window-stack')
        await popup.getByText('批量时独立提问', { exact: true }).first().waitFor()
        // CHECK probes-early-batch-pending-open
        assert.equal(await check.isChecked(), false)
        assert.equal(await p.locator('.thread-entry input:checked').count(), 0)
        assert.ok(await button(p, '关闭批量管理').isVisible())
        await choose(close)
        await gone(popup)
        assert.equal(
          windowWrites.length + interactionWrites.length + lifecycleWrites.length + commandWrites.length,
          0,
        )
      },
      mobile ? phone : {},
      async (ctx) => {
        const { presentQuestions } = await fromProject('tests/workspace/question-cards.mjs')
        presentQuestions(
          ctx,
          [{ id: 'choice', header: '确认', question: '批量时独立提问', isOther: true, options: [] }],
          false,
          true,
        )
      },
    ),
  )
}

test('phone batch manual recheck retains the same batch and the menu opens only its scoped records', () =>
  workbench(
    async ({ page: p, sessionRow, menu, lifecycleWrites, commandWrites }) => {
      await button(p, '批量管理').tap()
      await field(p, '批量操作').selectOption('archive')
      await sessionRow(title).locator('.thread-row').tap()
      await button(p, '确认归档 1 项').tap()
      const results = p.getByRole('region', { name: '批量操作结果' })
      await results.getByText(/结果待核对样例 · 结果未知/).waitFor()
      const { batchId, items } = lifecycleWrites[0].body
      const result = await getAfterTap(p, button(results, '核对批次'), 'batches/' + batchId)
      // CHECK probes-early-mobile-check-batch
      assert.equal(result.batchId, batchId)
      assert.equal(result.items[0].operationId, items[0].operationId)
      assert.equal(await results.locator('li code').textContent(), items[0].operationId)
      assert.equal(lifecycleWrites.length, 1)
      await button(p, '关闭批量管理').tap()
      await sessionRow(title).locator('.thread-row').tap()
      // The reader labels every unresolved non-rename operation as a resume check.
      const label = button(p, '核对恢复操作')
      await label.waitFor()
      const [reader] = await Promise.all([
        getAfterTap(p, label, 'operations?threadId=batch-unknown'),
        p.waitForResponse((r) => r.url().endsWith('/batches/' + batchId)),
      ])
      // CHECK probes-early-mobile-archive-as-resume
      assert.equal(reader.items[0].action, 'archive')
      assert.equal(reader.items[0].operationId, items[0].operationId)
      assert.equal(await button(p, '核对命名操作').count(), 0)
      assert.equal(await button(p, '恢复会话').count(), 0)
      assert.equal(lifecycleWrites.length, 1)
      await button(p, '当前会话更多操作').tap()
      const check = button(menu, '核对管理操作')
      await check.waitFor()
      // CHECK probes-early-mobile-menu-pending
      assert.equal(await menu.locator('code').textContent(), items[0].operationId)
      assert.ok(await button(menu, '重命名').isDisabled())
      assert.ok(await button(menu, '永久删除').isDisabled())
      const [pending] = await Promise.all([
        getAfterTap(p, check, 'operations?threadId=batch-unknown'),
        p.waitForResponse((r) => r.url().endsWith('/batches/' + batchId)),
      ])
      const panel = history(p)
      await panel.locator('.operation-history-item').filter({ hasText: items[0].operationId }).waitFor()
      // CHECK probes-early-mobile-check-menu
      assert.equal(pending.items[0].operationId, items[0].operationId)
      assert.ok(await field(panel, '仅当前会话').isChecked())
      assert.equal(await menu.count(), 0)
      assert.equal(lifecycleWrites.length, 1)
      assert.equal(commandWrites.length, 0)
    },
    handset,
    prepare,
    rows,
  ))

test('phone naming check is available for an ordinary manual rename with a lost result', () =>
  workbench(
    async ({ page: p, menu, sessionRow, lifecycleWrites, commandRecords, commandWrites }) => {
      await sessionRow(title).locator('.thread-row').tap()
      await button(p, '当前会话更多操作').tap()
      await button(menu, '重命名').tap()
      const rename = modal(p, '重命名会话')
      await field(rename, '新名称').fill('验证范围')
      await button(rename, '重命名会话').tap()
      const previous = button(rename, '核对上次操作')
      await previous.waitFor()
      const id = lifecycleWrites[0].body.operationId
      assert.equal(lifecycleWrites[0].body.archived, false)
      assert.ok(await button(rename, '重命名会话').isDisabled())
      await previous.tap()
      const panel = history(p)
      await panel.locator('.operation-history-item').filter({ hasText: id }).waitFor()
      // CHECK probes-early-mobile-check-previous
      assert.ok(await field(panel, '仅当前会话').isChecked())
      assert.equal(await rename.count(), 0)
      assert.equal(await menu.count(), 0)
      await button(panel, '关闭操作记录').tap()
      const check = button(p, '核对命名操作')
      await check.waitFor()
      const read = () => getAfterTap(p, check, 'operations?threadId=batch-unknown')
      const before = await read()
      // CHECK probes-early-mobile-check-rename
      assert.ok(
        before.items.some((i) => i.action === 'rename' && i.operationId === id && i.state === 'unknown'),
      )
      assert.equal(await p.locator('.reader-lifecycle .receipt-id').textContent(), id)
      // The one-ID background poll must stay unknown. Only the explicit list check settles it.
      await p.route(/\/targets\/west\/operations\?threadId=batch-unknown$/, (r) =>
        r.fulfill({
          json: { items: [{ ...commandRecords.find((i) => i.operationId === id), state: 'rejected' }] },
        }),
      )
      const after = await read()
      await gone(check)
      assert.ok(after.items.some((i) => i.operationId === id && i.state === 'rejected'))
      assert.equal(lifecycleWrites.length, 1)
      assert.equal(commandWrites.length, 0)
    },
    handset,
    prepare,
    rows,
  ))
test('phone manual resume check keeps the operation read-only and scoped until a response is final', () =>
  workbench(async ({ page: p, commandRecords, commandWrites, sessionRow }) => {
    await button(p, /加载更多会话/).tap()
    await sessionRow('历史项目').locator('.thread-row').tap()
    const posts = []
    await p.route('**/threads/older-id/resume', async (r) => {
      const op = {
        action: 'resume',
        targetId: 'west',
        threadId: 'older-id',
        operationId: r.request().postDataJSON().operationId,
        state: 'unknown',
        reviewed: false,
      }
      posts.push(op)
      commandRecords.push(op)
      await r.abort()
    })
    const restore = button(p, '恢复会话')
    await restore.tap()
    const check = button(p, '核对恢复操作')
    const read = () => getAfterTap(p, check, 'operations?threadId=older-id')
    await p.locator('.reader-lifecycle .receipt-id').waitFor()
    const first = await read()
    // CHECK probes-early-mobile-check-resume
    assert.equal(first.items[0].operationId, posts[0].operationId)
    assert.equal(await p.locator('.reader-lifecycle .receipt-id').textContent(), posts[0].operationId)
    assert.ok(await restore.isDisabled())
    await p.route(/\/targets\/west\/operations\?threadId=older-id$/, (r) =>
      r.fulfill({ json: { items: [{ ...posts[0], state: 'confirmed' }] } }),
    )
    const next = await read()
    await gone(check)
    assert.equal(next.items[0].state, 'confirmed')
    assert.equal(posts.length, 1)
    assert.equal(commandWrites.length, 0)
  }, handset))

for (const mobile of [false, true]) {
  const activate = (control) => (mobile ? control.tap() : control.click())
  test('creation records stay available after a definite rejection, mobile=' + mobile, () =>
    workbench(
      async ({ page: p, commandRecords, commandWrites, lifecycleWrites }) => {
        const sent = []
        await p.route('**/targets/west/threads', async (r) => {
          if (r.request().method() !== 'POST') return r.fallback()
          const body = r.request().postDataJSON()
          sent.push(body)
          const op = {
            action: 'create',
            targetId: 'west',
            threadId: null,
            operationId: body.operationId,
            state: 'rejected',
            reviewed: false,
            updatedAt: 1,
          }
          commandRecords.push(op)
          return r.fulfill({ json: op })
        })
        await activate(button(p, '新建会话'))
        const form = modal(p, '新建会话')
        await field(form, '新建会话连接').selectOption('west')
        await activate(button(p, '工作目录'))
        await activate(button(p, '加载更多目录'))
        await activate(p.getByRole('radio', { name: /west-page-two/ }))
        await activate(button(p, '选择此目录'))
        await activate(button(form, '创建会话'))
        await form
          .getByRole('alert')
          .filter({ hasText: /后台未执行/ })
          .waitFor()
        // CHECK probes-early-rejected-create-entry
        assert.equal(await button(form, '核对新建操作').count(), 0)
        assert.ok(await button(form, '查看操作记录').isEnabled())
        assert.ok(await button(form, '创建会话').isEnabled())
        const [response] = await Promise.all([
          p.waitForResponse(
            (r) => r.request().method() === 'GET' && r.url().includes('/west/operation-history'),
          ),
          activate(button(form, '查看操作记录')),
        ])
        const panel = modal(p, '操作记录')
        await panel.locator('.operation-history-item').filter({ hasText: sent[0].operationId }).waitFor()
        // CHECK probes-early-rejected-create-records
        assert.equal(new URL(response.url()).searchParams.has('threadId'), false)
        assert.equal(await form.count(), 0)
        assert.equal(sent.length, 1)
        assert.equal(commandWrites.length + lifecycleWrites.length, 0)
      },
      mobile ? handset : fixed,
    ),
  )
}

test('a phone can open device records for an unconfirmed creation without another creation request', () =>
  workbench(async ({ page: p, controls, lifecycleWrites, commandWrites }) => {
    controls.loseCreation = true
    await button(p, '新建会话').tap()
    await field(p, '新建会话连接').selectOption('west')
    await button(p, '工作目录').tap()
    await button(p, '加载更多目录').tap()
    await p.getByRole('radio', { name: /west-page-two/ }).tap()
    await button(p, '选择此目录').tap()
    await button(p, '创建会话').tap()
    await p.getByText('操作结果待核对', { exact: true }).waitFor()
    const list = await getAfterTap(p, button(p, '查看操作记录'), 'operation-history')
    const panel = modal(p, '操作记录')
    const id = lifecycleWrites[0].body.operationId
    await panel.locator('.operation-history-item').filter({ hasText: id }).waitFor()
    // CHECK probes-early-mobile-create-records
    assert.ok(list.items.some((i) => i.action === 'create' && i.state === 'unknown' && i.operationId === id))
    assert.equal(await modal(p, '新建会话').count(), 0)
    assert.equal(lifecycleWrites.length, 1)
    assert.equal(commandWrites.length, 0)
  }, handset))

for (const mobile of [false, true]) {
  const activate = (control) => (mobile ? control.tap() : control.click())
  for (const [action, entry, caption, send] of [
    ['rename', '重命名', '重命名会话', '重命名会话'],
    ['unarchive', '恢复归档', '恢复归档', '恢复归档'],
    ['delete', '永久删除', '永久删除会话', '确认删除'],
  ]) {
    test(
      'archived unresolved ' +
        action +
        ': reader checks are inert but the menu still checks the scope, mobile=' +
        mobile,
      () =>
        workbench(
          async ({
            page: p,
            sessionRow,
            statusFilter,
            lifecycleWrites,
            commandWrites,
            menu,
            commandRecords,
          }) => {
            await statusFilter.selectOption('archived')
            await activate(sessionRow(title).locator('.thread-row'))
            await activate(button(p, '当前会话更多操作'))
            if (!mobile) await button(menu, '展开全部操作').click()
            await activate(button(menu, entry))
            const dialog = modal(p, caption)
            if (action === 'rename') await field(dialog, '新名称').fill('归档范围核验')
            await activate(button(dialog, send))
            await button(dialog, '核对上次操作').waitFor()
            const id = lifecycleWrites[0].body.operationId
            assert.equal(lifecycleWrites[0].action, action)
            await activate(button(dialog, '取消'))
            await activate(button(menu, '关闭会话管理'))
            const reader = p.locator('.reader-lifecycle')
            const check = button(reader, action === 'rename' ? '核对命名操作' : '核对恢复操作')
            await check.waitFor()
            const reads = []
            p.on('request', (req) => {
              if (
                req.method() === 'GET' &&
                req.url().includes('/targets/west/operations?threadId=batch-unknown')
              )
                reads.push(req)
            })
            await check.evaluate((el) => {
              el.addEventListener(
                'click',
                () => {
                  window.checkAccepted = true
                },
                { once: true },
              )
            })
            await activate(check)
            await tick(p)
            // CHECK probes-early-archive-reader-check-blocked
            assert.equal(await p.evaluate(() => window.checkAccepted), true)
            assert.equal(reads.length, 0)
            assert.ok(await check.isEnabled())
            assert.equal(await reader.getByRole('alert').count(), 0)
            assert.equal(await reader.locator('.receipt-id').textContent(), id)
            // Only a list check settles this receipt. A timed single-ID read still reports unknown.
            await p.route(/\/targets\/west\/operations\?threadId=batch-unknown$/, (r) =>
              r.fulfill({
                json: { items: [{ ...commandRecords.find((i) => i.operationId === id), state: 'rejected' }] },
              }),
            )
            await activate(button(p, '当前会话更多操作'))
            if (!mobile) await button(menu, '展开全部操作').click()
            const fromMenu = button(menu, '核对管理操作')
            await fromMenu.waitFor()
            assert.ok(await button(menu, entry).isDisabled())
            await activate(fromMenu)
            await menu.getByText('后台未执行该操作。', { exact: true }).waitFor()
            // CHECK probes-early-archive-check-works
            assert.equal(reads.length, 1)
            assert.ok(await button(menu, entry).isEnabled())
            assert.equal(await fromMenu.count(), 0)
            await activate(button(menu, '关闭会话管理'))
            assert.equal(await check.count(), 0)
            assert.equal(lifecycleWrites.length, 1)
            assert.equal(commandWrites.length, 0)
          },
          mobile ? handset : fixed,
          (ctx) =>
            ctx.created.push({ target: 'west', archived: true, thread: ctx.row('batch-unknown', title) }),
        ),
    )
  }
}
