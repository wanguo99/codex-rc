import { assert, button, field, focused, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

test('手机在全部操作中点按查找消息和会话详情，归档会话只用已有数据', async () => {
  for (const archived of [false, true]) {
    const title = archived ? '归档样例' : '项目 A'
    const personal = { revision: 3, settings: { sessionMenuActions: ['search', 'details'] } }
    await workbench(
      async ({
        page: p,
        sessionRow,
        statusFilter,
        menu,
        commandWrites,
        lifecycleWrites,
        interactionWrites,
      }) => {
        if (archived) await statusFilter.selectOption('archived')
        await sessionRow(title).locator('.thread-row').tap()
        await p.locator('.chat-heading').getByText(title, { exact: true }).waitFor()
        const more = button(p, '当前会话更多操作')
        const all = menu.getByRole('region', { name: '全部操作', exact: true })
        const common = menu.getByRole('region', { name: '常用操作', exact: true })
        const requests = []
        p.on('request', (req) => {
          if (new URL(req.url()).pathname.endsWith('/details')) requests.push(req.method())
        })
        await more.tap()
        await button(common, '查找消息').waitFor()
        assert.equal(await button(all, '展开全部操作').count(), 0)
        await button(all, '查找消息').tap()
        await gone(menu)
        const query = field(p, '查找已加载消息')
        await query.waitFor()
        await tick(p)
        // CHECK refresh-mobile-all-search
        assert.ok(await focused(query))
        assert.deepEqual(requests, [])
        await button(p, '关闭消息查找').tap()
        await gone(query)
        await tick(p)
        assert.ok(await focused(more))

        await more.tap()
        await button(common, '会话详情').waitFor()
        await Promise.all([
          archived ? Promise.resolve() : p.waitForRequest('**/targets/east/threads/shared/details'),
          button(all, '会话详情').tap(),
        ])
        await gone(menu)
        const details = p.getByRole('dialog', { name: '会话详情', exact: true })
        const close = button(details, '关闭会话详情')
        await close.waitFor()
        await tick(p)
        // CHECK refresh-mobile-all-details
        assert.equal(await details.locator('.dialog-body > strong').innerText(), title)
        assert.equal(await button(details, '目标/子会话').getAttribute('aria-pressed'), 'true')
        assert.ok(await focused(close))
        assert.deepEqual(requests, archived ? [] : ['GET'])
        await close.tap()
        await gone(details)
        await tick(p)
        assert.ok(await focused(more))
        assert.deepEqual(commandWrites, [])
        assert.deepEqual(interactionWrites, [])
        assert.deepEqual(lifecycleWrites, [])
      },
      { ...phone, personal, holdVersions: () => true },
      (ctx) => {
        if (archived)
          ctx.created.push({ target: 'west', archived: true, thread: ctx.row('created-1', title) })
      },
    )
  }
})
