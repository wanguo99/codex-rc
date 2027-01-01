import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const base = '**/targets/east/threads/shared'
const blank = '保留输入框草稿，绝不自动并入阶段请求'
const inputVersion = 'a'.repeat(64)
export async function preflight(workbench, fixture) {
  const unset = 'W19-348',
    prompt = 'W19-351',
    input = 'W19-352',
    mode = 'W19-353',
    pending = 'W19-354'
  const { onNextMessagePreflight } = await import('../../run/frontend/tests/workspace/message-preflight.mjs')
  for (const branch of ['unset', 'input', 'mode', 'pending']) {
    const active = ['unset', 'input'].includes(branch)
    await workbench(
      async (ctx) => {
        const { page: p, open, controls, input: composer, commandWrites, writes, a, switching } = ctx
        await open()
        await composer.fill(blank)
        if (branch === 'unset') {
          const [chooser] = await Promise.all([p.waitForEvent('filechooser'), button(p, '添加附件').click()])
          await chooser.setFiles({
            name: 'example.txt',
            mimeType: 'text/plain',
            buffer: Buffer.from('不拼入附件的内容'),
          })
          await p.getByRole('list', { name: '待发送文件' }).getByText('example.txt').waitFor()
        }
        await p.locator('button.send:enabled').waitFor()
        await button(p.locator('.chat-header'), '工作计划').click()
        const panel = p.locator('.plan-window'),
          request = panel.locator('.plan-request:enabled')
        await request.waitFor()
        if (branch === 'unset') {
          check(
            unset,
            [a.collaborationMode, await request.getAttribute('title'), commandWrites.length],
            [null, '追加消息核对进度', 0],
          )
          await request.evaluate((el) => {
            el.click()
            el.click()
          })
          await panel.getByText('已发送，等待 Codex 回复').waitFor()
          const { action, body } = commandWrites[0]
          check(
            unset,
            [action, body.expectedTurnId, body.inputVersion, !!body.followCurrent, commandWrites.length],
            ['message', 'fixture-active', inputVersion, false, 1],
          )
          const exact =
            '请按已确认的方案和实际进度调用 update_plan，每个阶段一项，按原顺序列出完整清单。已完成的保留并标为 completed，当前阶段为 in_progress，其余为 pending。保留 Goal，不重复执行。从当前进度继续，每完成一个阶段就更新完整清单。工具不可用时请说明并在对话中列出进度。'
          check(
            prompt,
            [body.text, 'images' in body, 'files' in body, await composer.inputValue(), switching.writes],
            [exact, false, false, blank, []],
          )
          return
        }
        let intercepted = 0
        await onNextMessagePreflight(p, async (route) => {
          intercepted++
          if (branch === 'input')
            controls.controlStatusOverride = { inputVersion: 'b'.repeat(64), serialMessages: true }
          if (branch === 'mode') Object.assign(a, { collaborationMode: 'plan', modeRevision: '2'.repeat(32) })
          if (branch === 'pending') Object.assign(a, { pendingCount: 1, needsAttention: true })
          await route.fallback()
        })
        await request.click()
        const notice = panel.getByText(/已变化|已有新输入/)
        await notice.waitFor()
        const id = { input, mode, pending }[branch]
        check(
          id,
          [
            intercepted,
            await notice.isVisible(),
            writes.filter((path) => path.endsWith('/messages')),
            commandWrites,
            switching.writes,
            await composer.inputValue(),
          ],
          [1, true, [], [], [], blank],
        )
      },
      {},
      async (ctx) => {
        await fixture(ctx)
        Object.assign(ctx.a, {
          collaborationMode: branch === 'unset' ? null : 'default',
          proposalRevision: null,
          proposalPending: false,
          status: active ? 'active' : 'idle',
          activeTurnId: active ? 'fixture-active' : null,
        })
        ctx.controls.controlStatusOverride = { inputVersion, serialMessages: true }
        await ctx.page.route(base + '/details?*', (route) =>
          route.fulfill({
            json: { targetId: 'east', epoch: ctx.versions.east.epoch, threadId: 'shared', thread: ctx.a },
          }),
        )
      },
    )
  }
}
