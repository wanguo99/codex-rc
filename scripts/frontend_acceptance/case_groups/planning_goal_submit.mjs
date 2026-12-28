import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const proposal = {
  text: '核对创建目标与退出讨论',
  revision: 'e'.repeat(64),
  truncated: false,
  turnId: 'turn',
  itemId: 'item',
}
const initial = 'a'.repeat(32)
const switched = '1'.repeat(32)
const draft = '聊天输入框中的独立草稿'
const objective = '提交经编辑的方案'
const mobile = { hasTouch: true, viewport: { width: 320, height: 620 } }

async function install(ctx, fixture, plan) {
  await fixture(ctx)
  const { page: p, versions, a, commandRecords } = ctx
  const base = '**/targets/east/threads/shared/'
  const scope = { targetId: 'east', epoch: versions.east.epoch, threadId: 'shared' }
  Object.assign(a, {
    collaborationMode: plan ? 'plan' : 'default',
    modeRevision: initial,
    proposalRevision: proposal.revision,
    proposalPending: false,
  })
  const state = (ctx.creation = { writes: [], goal: null })
  await p.route(base + 'details?*', (route) => {
    const kind = new URL(route.request().url()).searchParams.get('section')
    return route.fulfill({
      json: {
        ...scope,
        thread: a,
        ...(kind === 'plan'
          ? { proposal }
          : {
              goal: { goal: state.goal, creationModes: true, attachmentSupported: true },
              adoptedProposal: state.goal ? proposal : null,
            }),
      },
    })
  })
  await p.route(base + 'goal', async (route) => {
    const body = route.request().postDataJSON()
    state.writes.push({ method: route.request().method(), body })
    await state.hold?.promise
    const status = state.reject ? 'rejected' : 'confirmed'
    const op = {
      ...scope,
      state: status,
      operationId: body.operationId,
      action: 'goal',
      reviewed: false,
      updatedAt: 4,
    }
    if (!state.reject) {
      state.goal = {
        objective: body.objective,
        status: body.creationMode === 'start' ? 'active' : 'paused',
        updatedAt: 3,
      }
      if (body.creationMode === 'start') op.goalStart = 'observed'
    }
    commandRecords.push(op)
    await route.fulfill({ json: op })
  })
}
export async function submit(workbench, fixture) {
  const paused = 'W19-276',
    start = 'W19-277',
    invalid = 'W19-279',
    skip = 'W19-281',
    bound = 'W19-283',
    failed = 'W19-302',
    retry = 'W19-303',
    leaving = 'W19-782',
    pending = 'W19-783'
  for (const [plan, mode, refusal] of [
    [true, 'start', false],
    [true, 'paused', false],
    [false, 'paused', false],
    [true, 'start', true],
  ]) {
    await workbench(
      async ({ page: p, open, input, creation, switching, commandWrites, a, versions, reads }) => {
        await open()
        await input.fill(draft)
        await button(p.locator('.chat-header'), '工作计划').tap()
        const panel = p.getByRole('dialog', { name: '工作计划', exact: true })
        await button(panel, '创建目标').tap()
        const target = p.getByRole('dialog', { name: '任务目标', exact: true })
        const field = target.getByLabel('目标内容', { exact: true })
        const save = button(target, '仅创建目标'),
          run = button(target, '创建并开始')
        const action = mode === 'paused' ? save : run
        const startFlow = plan && mode === 'start' && !refusal
        if (startFlow) {
          await field.fill('超'.repeat(30001))
          check(
            invalid,
            [
              await run.isDisabled(),
              await save.isDisabled(),
              (await target.getByText(/30000/).count()) > 0,
              a.collaborationMode,
              switching.writes,
              creation.writes,
            ],
            [true, true, true, 'plan', [], []],
          )
          switching.hold = Promise.withResolvers()
          creation.hold = Promise.withResolvers()
        }
        await field.fill(objective)
        creation.reject = refusal
        const controlCount = () => reads.filter((path) => path.endsWith('/control')).length
        const before = controlCount()
        try {
          // Progress appears before preflight finishes. Observe the real
          // settings request before counting it, while the reply stays held.
          await Promise.all([
            startFlow && p.waitForRequest('**/targets/east/threads/shared/settings'),
            action.tap(),
          ])
          if (startFlow) {
            const warnings = target.locator('.caution,[role=alert]')
            await target.getByText(/正在退出 Plan/).waitFor()
            check(
              leaving,
              [
                await run.isDisabled(),
                await warnings.count(),
                switching.writes.length,
                creation.writes,
                await field.inputValue(),
              ],
              [true, 0, 1, [], objective],
            )
            switching.hold.resolve()
            await target.getByText(/正在创建目标并核对启动状态/).waitFor()
            check(
              pending,
              [
                await save.isDisabled(),
                await warnings.count(),
                await field.inputValue(),
                await run.isDisabled(),
              ],
              [true, 0, objective, true],
            )
          }
        } finally {
          switching.hold?.resolve()
          creation.hold?.resolve()
        }
        if (refusal) {
          const alert = target.getByText(/已退出 Plan，目标创建失败，已保留草稿/)
          await alert.waitFor()
          check(
            failed,
            [
              await alert.isVisible(),
              a.collaborationMode,
              await field.inputValue(),
              await run.isEnabled(),
              creation.writes.length,
              commandWrites,
            ],
            [true, 'default', objective, true, 1, []],
          )
          creation.reject = false
          await run.tap()
        }
        await target.getByText(mode === 'paused' ? /^已暂停$/ : /已收到新一轮启动事件/).waitFor()
        const { body, method } = creation.writes.at(-1)
        const id = mode === 'start' ? start : paused
        check(
          id,
          [
            method,
            body.objective,
            body.creationMode,
            body.connectionEpoch,
            creation.writes.length,
            a.collaborationMode,
            switching.writes.map((x) => x.collaborationMode),
            await input.inputValue(),
            commandWrites,
          ],
          [
            'PATCH',
            objective,
            mode,
            versions.east.epoch,
            refusal ? 2 : 1,
            'default',
            plan ? ['default'] : [],
            draft,
            [],
          ],
        )
        check(
          bound,
          [
            body.expectedProposalRevision,
            body.expectedModeRevision,
            'expectedSwitchRevision' in body,
            body.expectedSwitchRevision,
          ],
          [
            proposal.revision,
            plan ? switched : initial,
            plan && !refusal,
            plan && !refusal ? initial : undefined,
          ],
        )
        if (!plan) {
          check(
            skip,
            [
              switching.writes,
              body.expectedModeRevision,
              'expectedSwitchRevision' in body,
              controlCount() > before,
            ],
            [[], initial, false, true],
          )
        }
        if (refusal) {
          const first = creation.writes[0].body
          check(
            retry,
            [
              Boolean(first.operationId && body.operationId && first.operationId !== body.operationId),
              body.objective,
              first.objective,
              first.expectedSwitchRevision,
              body.expectedSwitchRevision,
              switching.writes.length,
              commandWrites,
            ],
            [true, objective, objective, initial, undefined, 1, []],
          )
        }
      },
      mobile,
      (ctx) => install(ctx, fixture, plan),
    )
  }
}
