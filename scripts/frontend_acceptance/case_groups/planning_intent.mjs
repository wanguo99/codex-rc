import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const draft = '本地输入保留'
const filepath = 'example.txt'
const exact = (p, t) => p.getByText(t, { exact: true })
export async function intent(workbench, fixture, p) {
  const activeMode = 'W19-537',
    generate = 'W19-772',
    revise = 'W19-773',
    wait = 'W19-774',
    blocked = 'W19-775',
    race = 'W19-776',
    clarify = 'W19-777',
    revision = 'W19-778',
    hint = 'W19-785'
  const { onNextMessagePreflight } = await import('../../run/frontend/tests/workspace/message-preflight.mjs')
  const proposal = { text: '原始方案', revision: 'b'.repeat(64), truncated: false }
  for (const branch of ['steps', 'active', 'pending', 'revise', 'generate', 'leave', 'enter']) {
    const running = branch === 'active' || branch === 'steps',
      plan = branch !== 'steps' && branch !== 'enter',
      existing = branch === 'revise' || branch === 'pending'
    await workbench(
      async (ctx) => {
        const { page: p, open, input, a, commandWrites, settingsWrites, switching } = ctx
        await open()
        await input.fill(draft)
        if (!running && branch !== 'pending') {
          const [picker] = await Promise.all([p.waitForEvent('filechooser'), button(p, '添加附件').click()])
          await picker.setFiles({
            name: filepath,
            mimeType: 'text/plain',
            buffer: Buffer.from('仅保留在输入框中'),
          })
          await p.getByRole('list', { name: '待发送文件' }).getByText(filepath).waitFor()
        }
        await p.locator('button.send:enabled').waitFor()
        await button(p.locator('.chat-header'), '工作计划').click()
        const panel = p.locator('.plan-window')
        const request = panel.locator('.plan-request')
        await request.waitFor()
        const controls = panel.locator('.plan-row button')
        const titles = await controls.evaluateAll((els) => els.map((el) => el.title))
        const verb = plan ? '发消息整理方案' : running ? '追加消息核对进度' : '发消息整理阶段清单'
        check(
          hint,
          [titles, commandWrites, settingsWrites],
          [
            [
              plan ? '退出方案讨论，切回普通模式' : '只讨论方案，不执行任务',
              verb,
              branch === 'revise' ? '带入最新方案，确认后创建' : '先查看目标，再确认操作',
            ],
            [],
            [],
          ],
        )
        if (running || branch === 'pending') {
          if (running) {
            await panel.locator('.plan-mode').evaluate((el) => el.click())
            check(
              activeMode,
              [await panel.locator('.plan-mode').isDisabled(), await request.isEnabled(), switching.writes],
              [true, !plan, []],
            )
          }
          if (plan) {
            const id = running ? wait : blocked
            await request.evaluate((el) => el.click())
            check(
              id,
              [
                await request.isDisabled(),
                await exact(
                  panel,
                  running ? '本轮结束后可请求计划' : '请核对会话模式、待办和权限',
                ).isVisible(),
                commandWrites,
              ],
              [true, true, []],
            )
          }
          return
        }
        if (branch === 'leave' || branch === 'enter') {
          let checked = false
          await onNextMessagePreflight(p, async (route) => {
            checked = true
            Object.assign(a, { collaborationMode: plan ? 'default' : 'plan', modeRevision: 'f'.repeat(32) })
            await route.fallback()
          })
          await request.click()
          await panel.getByText(/已变化|已有新输入/).waitFor()
          check(
            race,
            [
              checked,
              commandWrites,
              switching.writes,
              await input.inputValue(),
              await p.getByRole('list', { name: '待发送文件' }).getByText(filepath).count(),
            ],
            [true, [], [], draft, 1],
          )
          return
        }
        const id = existing ? revise : generate
        await request.click()
        await exact(panel, '已发送，等待 Codex 回复').waitFor()
        const { action, body } = commandWrites[0]
        const expected =
          '请根据已讨论的需求和反馈' +
          (existing ? '修订' : '生成') +
          '方案，按阶段列出实施步骤和验收条件。只讨论，不执行任务或修改文件。'
        check(
          id,
          [
            action,
            body.text,
            body.expectedTurnId,
            !!body.followCurrent,
            'images' in body,
            'files' in body,
            commandWrites.length,
            switching.writes,
            await input.inputValue(),
            await p.getByRole('list', { name: '待发送文件' }).getByText(filepath).count(),
          ],
          ['message', expected, null, false, false, false, 1, [], draft, 1],
        )
      },
      {},
      async (ctx) => {
        await fixture(ctx)
        Object.assign(ctx.a, {
          collaborationMode: plan ? 'plan' : 'default',
          proposalRevision: existing ? proposal.revision : null,
          proposalPending: branch === 'pending',
          status: running ? 'active' : 'idle',
          activeTurnId: running ? 'fixture-active' : null,
        })
        ctx.controls.controlStatusOverride = { inputVersion: 'a'.repeat(64), serialMessages: true }
        await ctx.page.route('**/targets/east/threads/shared/details?*', (r) =>
          r.fulfill({
            json: {
              targetId: 'east',
              epoch: ctx.versions.east.epoch,
              threadId: 'shared',
              thread: ctx.a,
              proposal: existing ? proposal : null,
            },
          }),
        )
      },
    )
  }
  const request = p.locator('.plan-request')
  for (const mode of ['plan', 'default']) {
    await p.evaluate(async (mode) => {
      window.sent = []
      await window.mount('workspace/PlanActions.vue', {
        scope: { target: 'a', threadId: 'task', epoch: 'e' },
        thread: { id: 'task', status: 'idle', collaborationMode: mode },
        environment: '演示',
        writable: true,
        busy: false,
        receivedSteps: false,
        requestPlan: async (_, text, signal, kind) => {
          window.sent.push(kind)
          return ''
        },
      })
    }, mode)
    await request.click()
    await exact(p, '已发送，等待 Codex 回复').waitFor()
    const relevant = mode === 'plan' ? 'proposalRevision' : 'planRevision',
      other = mode === 'plan' ? 'planRevision' : 'proposalRevision'
    const patch = (changes) => p.evaluate((changes) => Object.assign(window.props.thread, changes), changes)
    await patch({ [other]: 'other' })
    check(
      revision,
      [await request.isDisabled(), await p.evaluate(() => window.sent)],
      [true, [mode === 'plan' ? 'proposal' : 'steps']],
    )
    await patch({ [relevant]: 'new' })
    check(revision, [await request.isEnabled(), await exact(p, '已发送，等待 Codex 回复').count()], [true, 0])
    await request.click()
    await patch({ activeTurnId: 'question', status: 'active' })
    check(clarify, await request.isDisabled(), true)
    await patch({ activeTurnId: null, status: 'idle' })
    check(clarify, [await request.isEnabled(), await p.evaluate(() => window.sent.length)], [true, 2])
  }
}
