import { test, assert, button, field } from './harness.mjs'
import { workbench, phone, gone } from './workbench.mjs'

const frozen = { holdVersions: () => true }
const handset = { ...phone, ...frozen }
const modal = (p, name) => p.getByRole('dialog', { name, exact: true })
const title = '归档样例'
const archived = (ctx) =>
  ctx.created.push({ target: 'west', archived: true, thread: ctx.row('created-1', title) })

test('phone archived chat menu offers rename, with a separate explicit delete from the archive', () =>
  workbench(
    async ({ page: p, menu, created, statusFilter, sessionRow, lifecycleWrites, commandWrites }) => {
      const requests = []
      // This fixture's default single-item handlers only accept ordinary threads.
      // Keep the real menu and adapter and provide two synthetic archived receipts.
      for (const [action, suffix] of [
        ['rename', '/rename'],
        ['delete', ''],
      ]) {
        await p.route('**/targets/west/threads/created-1' + suffix, async (route) => {
          const request = route.request()
          const body = request.postDataJSON()
          requests.push({ method: request.method(), ...body })
          if (action === 'rename') created[0].thread.title = body.name
          else created.splice(0)
          await route.fulfill({
            json: {
              accepted: true,
              targetId: 'west',
              threadId: 'created-1',
              operationId: body.operationId,
              action,
              state: 'confirmed',
              reviewed: false,
            },
          })
        })
      }
      await statusFilter.selectOption('archived')
      await sessionRow(title).locator('.thread-row').tap()
      await button(p, '当前会话更多操作').tap()
      await button(menu, '恢复归档').waitFor()
      // CHECK probes-early-archive-tools
      assert.equal(await button(menu, '复制终端恢复命令').count(), 0)
      assert.equal(await menu.getByRole('switch', { name: '会话勿扰' }).count(), 0)
      for (const name of ['工作计划', '任务目标', '子智能体'])
        assert.equal(await button(menu, name).count(), 0)
      for (const name of ['查找消息', '会话详情', '重命名', '永久删除'])
        assert.ok(await button(menu, name).isEnabled())
      await button(menu, '重命名').tap()
      const rename = modal(p, '重命名会话')
      // CHECK probes-early-archive-menu-rename
      assert.equal(await field(rename, '新名称').inputValue(), title)
      assert.equal(requests.length, 0)
      await field(rename, '新名称').fill(' 改名后仍在归档 ')
      await button(rename, '重命名会话').tap()
      await p.getByRole('heading', { name: '改名后仍在归档', exact: true }).waitFor()
      // CHECK probes-early-archive-rename
      assert.deepEqual(requests[0], {
        method: 'POST',
        archived: true,
        connectionEpoch: 'west-epoch',
        name: '改名后仍在归档',
        operationId: requests[0].operationId,
      })
      await button(p, '当前会话更多操作').tap()
      await button(menu, '永久删除').tap()
      const deletion = modal(p, '永久删除会话')
      await button(deletion, '确认删除').tap()
      await gone(deletion)
      await gone(sessionRow('改名后仍在归档'))
      // CHECK probes-early-archive-delete
      assert.deepEqual(requests[1], {
        method: 'DELETE',
        archived: true,
        connectionEpoch: 'west-epoch',
        confirmId: 'created-1',
        operationId: requests[1].operationId,
      })
      assert.ok(requests[0].operationId && requests[1].operationId)
      assert.notEqual(requests[0].operationId, requests[1].operationId)
      assert.equal(requests.length, 2)
      assert.equal(lifecycleWrites.length + commandWrites.length, 0)
    },
    handset,
    archived,
  ))

for (const mobile of [false, true]) {
  const activate = (locator) => (mobile ? locator.tap() : locator.click())
  test('archived batch keeps archived flags on every deletion, mobile=' + mobile, () =>
    workbench(
      async ({ page: p, created, statusFilter, sessionRow, lifecycleWrites, commandWrites }) => {
        const sent = []
        await p.route('**/targets/west/batch', async (route) => {
          const body = route.request().postDataJSON()
          sent.push(body)
          created.splice(0)
          await route.fulfill({
            json: {
              targetId: 'west',
              epoch: 'west-epoch',
              batchId: body.batchId,
              action: body.action,
              items: body.items.map(({ threadId, operationId }) => ({
                threadId,
                operationId,
                state: 'confirmed',
                reviewed: false,
              })),
            },
          })
        })
        await statusFilter.selectOption('archived')
        await sessionRow(title).waitFor()
        await activate(button(p, '批量管理'))
        const select = field(p, '批量操作')
        // CHECK probes-early-archive-options
        assert.deepEqual(
          await select.locator('option').evaluateAll((entries) => entries.map((el) => el.value)),
          ['unarchive', 'delete', 'pin', 'unpin', 'seen'],
        )
        await select.selectOption('delete')
        await activate(sessionRow(title).locator('.thread-row'))
        await activate(button(p, '全选'))
        const confirm = button(p, '确认永久删除 2 项')
        await confirm.waitFor()
        assert.equal(sent.length, 0)
        await activate(confirm)
        await gone(sessionRow(title))
        // CHECK probes-early-archive-batch-delete
        assert.equal(sent.length, 1)
        assert.equal(sent[0].action, 'delete')
        assert.equal(sent[0].confirmed, true)
        assert.equal(sent[0].connectionEpoch, 'west-epoch')
        assert.deepEqual(sent[0].items.map((i) => [i.threadId, i.archived]).sort(), [
          ['created-1', true],
          ['created-2', true],
        ])
        assert.equal(new Set(sent[0].items.map((i) => i.operationId)).size, 2)
        assert.equal(lifecycleWrites.length + commandWrites.length, 0)
      },
      mobile ? handset : frozen,
      (ctx) => {
        archived(ctx)
        ctx.created.push({ target: 'west', archived: true, thread: ctx.row('created-2', '另一个归档样例') })
      },
    ),
  )

  test('explicit new session from archived search opens the ordinary view, mobile=' + mobile, () =>
    workbench(
      async ({ page: p, statusFilter, deviceFilter, sessionRow, lifecycleWrites, commandWrites }) => {
        await statusFilter.selectOption('archived')
        await sessionRow(title).waitFor()
        if (!mobile) await activate(button(p, '搜索会话'))
        const search = field(p, '搜索会话')
        await search.fill('归档样例')
        const filtered = p.waitForResponse((r) => new URL(r.url()).searchParams.get('search') === title)
        await search.press('Enter')
        await filtered
        await sessionRow(title).waitFor()
        await activate(button(p, '新建会话'))
        await field(p, '新建会话连接').selectOption('west')
        await activate(button(p, '工作目录'))
        await activate(button(p, '加载更多目录'))
        await activate(p.getByRole('radio', { name: /west-page-two/ }))
        await activate(button(p, '选择此目录'))
        // CHECK probes-early-archive-create
        assert.equal(lifecycleWrites.length, 0)
        await activate(button(p, '创建会话'))
        await p.getByRole('heading', { name: '空白会话 2', exact: true }).waitFor()
        if (mobile) await button(p, '返回会话列表').tap()
        await sessionRow('空白会话 2').waitFor()
        // CHECK probes-early-archive-switch
        assert.equal(await sessionRow(title).count(), 0)
        assert.equal(await deviceFilter.inputValue(), '')
        assert.equal(await search.inputValue(), '')
        assert.equal(lifecycleWrites.length, 1)
        assert.equal(commandWrites.length, 0)
      },
      mobile ? handset : frozen,
      archived,
    ),
  )
}

test('phone opens a verified loaded but unattached session only after the attach control is tapped', () =>
  workbench(
    async ({ page: p, sessionRow, lifecycleWrites, commandWrites }) => {
      await sessionRow('辅助项目').locator('.thread-row').tap()
      const attach = button(p, '接入会话')
      await attach.waitFor()
      assert.equal(lifecycleWrites.length, 0)
      await attach.tap()
      await gone(attach)
      await p.locator('.composer textarea').waitFor()
      // CHECK probes-early-loaded-attach
      assert.equal(lifecycleWrites.length, 1)
      assert.equal(lifecycleWrites[0].path, '/api/v2/targets/east/threads/auxiliary-id/resume')
      assert.equal(commandWrites.length, 0)
    },
    handset,
    (ctx) => {
      ctx.a2.attached = ctx.a2.canSend = false
    },
  ))

for (const include of [false, true]) {
  test(
    'phone archived delete inspection and confirmation, include verified attached side chats=' + include,
    () =>
      workbench(
        async ({ page: p, menu, statusFilter, sessionRow, created, commandWrites, lifecycleWrites }) => {
          const checks = [],
            sent = []
          const sides = ['side-a', 'side-b'].map((threadId) => ({
            threadId,
            title: null,
            status: 'notLoaded',
            relation: 'attached',
            persistent: true,
            canInclude: true,
          }))
          await p.route('**/threads/created-1/delete-diagnostics?*', async (r) => {
            const req = r.request()
            const params = Object.fromEntries(new URL(req.url()).searchParams)
            checks.push([req.method(), params])
            return r.fulfill({
              json: {
                targetId: 'west',
                threadId: 'created-1',
                epoch: 'west-epoch',
                activeReferenceCount: 0,
                reason: include ? 'attached_dependency' : null,
                items: include ? sides : [],
                truncated: false,
              },
            })
          })
          await p.route('**/targets/west/threads/created-1', async (r) => {
            const req = r.request()
            const body = req.postDataJSON()
            sent.push({ method: req.method(), ...body })
            created.splice(0)
            return r.fulfill({
              json: {
                action: 'delete',
                targetId: 'west',
                threadId: 'created-1',
                operationId: body.operationId,
                accepted: true,
                state: 'confirmed',
                reviewed: false,
              },
            })
          })
          await statusFilter.selectOption('archived')
          await sessionRow(title).locator('.thread-row').tap()
          await button(p, '当前会话更多操作').tap()
          await button(menu, '永久删除').tap()
          const form = modal(p, '永久删除会话')
          const inspect = button(form, '检查占用')
          await inspect.waitFor()
          assert.equal(checks.length, 0)
          await inspect.tap()
          const section = form.getByRole('region', { name: '会话占用检查' })
          await section.waitFor()
          const again = button(section, '复查占用')
          await section
            .getByRole('status')
            .filter({ hasText: include ? /逐一勾选/ : /未发现占用/ })
            .waitFor()
          // CHECK probes-early-mobile-archive-inspect
          assert.deepEqual(checks, [['GET', { epoch: 'west-epoch', archived: 'true' }]])
          assert.equal(await inspect.count(), 0)
          assert.equal(sent.length, 0)
          if (!include) {
            await button(section, '确认删除').tap()
            await gone(form)
            // CHECK probes-early-mobile-archive-verified
            assert.equal(sent.length, 1)
            assert.equal(Object.hasOwn(sent[0], 'savedSideChatIds'), false)
          } else {
            const boxes = section.getByRole('checkbox')
            const review = button(section, '核对删除范围')
            const confirm = button(section, '确认删除主会话及 2 个侧聊')
            const select = async () => {
              await boxes.last().tap()
              // CHECK probes-early-mobile-archive-choose
              assert.ok(await boxes.last().isChecked())
              assert.ok(await review.isDisabled())
              await boxes.first().tap()
              assert.ok(await review.isEnabled())
            }
            await select()
            await review.tap()
            await confirm.waitFor()
            // CHECK probes-early-mobile-archive-review
            assert.equal(await boxes.count(), 0)
            assert.equal(sent.length, 0)
            await button(section, '返回选择').tap()
            // CHECK probes-early-mobile-archive-back
            assert.equal(await section.locator('input:checked').count(), 2)
            assert.equal(await confirm.count(), 0)
            await boxes.last().tap()
            // CHECK probes-early-mobile-archive-unchoose
            assert.equal(await section.locator('input:checked').count(), 1)
            assert.ok(await review.isDisabled())
            await again.tap()
            await boxes.last().waitFor()
            // CHECK probes-early-mobile-archive-recheck
            assert.deepEqual(checks, [
              ['GET', { epoch: 'west-epoch', archived: 'true' }],
              ['GET', { epoch: 'west-epoch', archived: 'true' }],
            ])
            assert.equal(await section.locator('input:checked').count(), 0)
            assert.ok(await review.isDisabled())
            await select()
            await review.tap()
            assert.equal(sent.length, 0)
            await confirm.tap()
            await gone(form)
            // CHECK probes-early-mobile-archive-confirm
            assert.equal(sent.length, 1)
            assert.deepEqual(sent[0].savedSideChatIds, ['side-a', 'side-b'])
          }
          assert.equal(sent[0].method, 'DELETE')
          assert.equal(sent[0].archived, true)
          assert.equal(sent[0].confirmId, 'created-1')
          assert.equal(sent[0].connectionEpoch, 'west-epoch')
          assert.equal(commandWrites.length + lifecycleWrites.length, 0)
        },
        handset,
        archived,
      ),
  )
}
