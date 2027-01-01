import { check } from './check.mjs'

const button = (p, name) => p.getByRole('button', { name, exact: true })
const dismiss = (p) => button(p, '关闭异步提问')
const local = (p) => button(p, '收起异步提问')
const status = async (p) => [
  await dismiss(p).count(),
  await local(p).isEnabled(),
  await p.evaluate(() => window.sends),
]
const blocked = async (p) => [
  await dismiss(p).isDisabled(),
  await local(p).isEnabled(),
  await p.evaluate(() => window.sends),
]

export async function absent(p, props) {
  const state = await status(p)
  if (props.dismissVersion) {
    check('W18-479', state, [0, true, []])
  } else if (props.blocking) {
    check('W18-480', state, [0, true, []])
  } else {
    check('W18-481', state, [0, true, []])
  }
}

export async function eligibility(p, mode, setup, question, open, workbench, fromProject) {
  check('W18-485', await blocked(p), [true, true, []])
  for (const [id, changes] of [
    ['W18-478', { dismissVersion: undefined }],
    ['W18-482', { questions: [{ id: '', question: '缺少题号', isOther: true }] }],
  ]) {
    await setup(p, mode === 'inline', [question('alpha', changes)])
    if (mode === 'expanded') await open(p).click()
    const before = await status(p)
    if (id === 'W18-478') {
      await local(p).click()
      const closed =
        mode === 'inline'
          ? await p.evaluate(() => window.calls.some(([event, key]) => event === 'close' && key === 'alpha'))
          : (await p.locator('.interaction-dock').count()) === 0
      const retained = await p.evaluate(() => [window.fixture.pending.map((item) => item.key), window.sends])
      check(id, [before, closed, retained], [[0, true, []], true, [['alpha'], []]])
    } else {
      check(id, before, [0, true, []])
    }
  }
  if (mode === 'dock') {
    await refresh(workbench, fromProject)
    await receipts(workbench, fromProject)
  }
}

export async function sent(p, blockedByApproval) {
  const state = await p.evaluate(() => [
    window.fixture.pending[0].contextVersion === undefined,
    window.fixture.pending[0].responseDisabled === true,
    window.fixture.previews,
    window.sends,
  ])
  if (blockedByApproval) {
    check('W18-484', state, [false, true, 0, [['alpha', { dismiss: true }, true]]])
  } else {
    check('W18-483', state, [true, false, 0, [['alpha', { dismiss: true }, true]]])
  }
}

export async function disabled(p, config) {
  const state = await blocked(p)
  if (config.permitted === false) {
    check('W18-486', state, [true, true, []])
  } else if (config.messagePermitted === false) {
    check('W18-487', state, [true, true, []])
  } else if (config.states) {
    check('W18-488', state, [true, true, []])
  } else {
    check('W18-489', state, [true, true, []])
  }
}

// These synthetic workspace routes deliberately stage a late receipt or a
// preflight change. No backend credentials, server or real session is used.
const interactions = '**/targets/east/threads/shared/interactions'
const response = interactions + '/card-q0/responses'
const sentence = '确认范围'
const updated = '请重新确认范围'
const revision = 'f'.repeat(64)
const record = (operationId, state) => ({
  targetId: 'east',
  threadId: 'shared',
  action: 'interaction',
  operationId,
  state,
  reviewed: false,
  updatedAt: 1,
  ...(state === 'confirmed' ? { accepted: true } : {}),
})
const properties = (body) => [
  body.dismiss,
  body.connectionEpoch,
  body.answers,
  body.choice,
  Object.keys(body).sort().join(','),
]
const dismissal = [
  true,
  'east-epoch',
  undefined,
  undefined,
  'connectionEpoch,contextVersion,dismiss,operationId',
]
const input = (p) => p.getByPlaceholder('输入其他操作或答案')
const present = async (ctx, presentQuestions) => {
  await ctx.open()
  const [request] = presentQuestions(
    ctx,
    [{ id: 'q0', header: '题目', question: sentence, isOther: true, options: [] }],
    false,
    true,
  )
  const stack = ctx.page.locator('.interaction-window-stack')
  await stack.getByText(sentence, { exact: true }).waitFor()
  return { stack, request, close: dismiss(stack), expand: button(stack, '输入') }
}

export async function refresh(workbench, fromProject) {
  const { presentQuestions } = await fromProject('tests/workspace/question-cards.mjs')
  await workbench(async (ctx) => {
    const { page, commandRecords, commandWrites, windowWrites } = ctx
    const { stack, request, close } = await present(ctx, presentQuestions)
    const original = request.dismissVersion
    const attempts = []
    await page.route(
      response,
      async (route) => {
        const body = route.request().postDataJSON()
        attempts.push(body)
        // The upstream question revision changes while the old response is in flight.
        request.questions = [{ ...request.questions[0], question: updated }]
        request.dismissVersion = revision
        request.contextVersion = 'b'.repeat(64)
        const receipt = record(body.operationId, 'confirmed')
        commandRecords.push(receipt)
        await route.fulfill({ json: receipt })
      },
      { times: 1 },
    )
    await close.click()
    await stack.getByText(updated, { exact: true }).waitFor()
    check(
      'W18-491',
      [
        attempts.length,
        properties(attempts[0]),
        attempts[0].contextVersion === original,
        original !== revision,
        await stack.getByText(sentence, { exact: true }).count(),
        await close.isEnabled(),
        windowWrites.length,
        commandWrites.length,
      ],
      [1, dismissal, true, true, 0, true, 0, 0],
    )
    await Promise.all([page.waitForResponse(response), close.click()])
    await stack.waitFor({ state: 'detached' })
    const second = windowWrites[0]
    check(
      'W18-490',
      [
        windowWrites.length,
        second.key,
        second.target,
        properties(second.body),
        second.body.contextVersion === revision,
        second.body.operationId !== attempts[0].operationId,
        commandWrites.length,
      ],
      [1, 'card-q0', 'east', dismissal, true, true, 0],
    )
  })
}

export async function receipts(workbench, fromProject) {
  const { presentQuestions } = await fromProject('tests/workspace/question-cards.mjs')
  await workbench(async (ctx) => {
    const { page, commandRecords, commandWrites, windowWrites } = ctx
    const { stack, request, close, expand } = await present(ctx, presentQuestions)
    const attempts = []
    const previousVersion = request.dismissVersion
    const answerVersion = request.contextVersion
    await expand.click()
    await input(stack).fill('原答案')
    await page.route(
      interactions,
      (route) => {
        request.dismissVersion = revision
        return route.fallback()
      },
      { times: 1 },
    )
    await close.click()
    const stale = stack.getByText(/本次操作未发送/)
    await stale.waitFor()
    check(
      'W18-492',
      [
        previousVersion !== request.dismissVersion,
        request.contextVersion === answerVersion,
        await stale.isVisible(),
        windowWrites.length,
        commandWrites.length,
      ],
      [true, true, true, 0, 0],
    )
    await page.route(response, (route) => {
      const body = route.request().postDataJSON()
      attempts.push(body)
      if (attempts.length === 1)
        return route.fulfill({
          status: 409,
          json: {
            detail: '合成拒绝',
            code: 'WRITE_REJECTED',
            phase: 'before_dispatch',
            nextAction: 'correct',
          },
        })
      const receipt = record(body.operationId, 'unknown')
      commandRecords.push(receipt)
      return route.fulfill({ json: receipt })
    })
    await close.click()
    await stack.getByText(/合成拒绝|交互请求未执行/).waitFor()
    await expand.click()
    check(
      'W18-493',
      [
        attempts.length,
        properties(attempts[0]),
        attempts[0].contextVersion === revision,
        await close.isEnabled(),
        await input(stack).inputValue(),
        commandWrites.length,
      ],
      [1, dismissal, true, true, '原答案', 0],
    )
    const receipt = page.waitForRequest('**/targets/east/operations/*')
    await close.evaluate((el) => {
      el.click()
      el.click()
    })
    await stack.getByText(/操作结果待核对，请勿重复提交/).waitFor()
    const read = await receipt
    check(
      'W18-494',
      [
        attempts.length,
        properties(attempts[1]),
        attempts[1].contextVersion === revision,
        attempts[1].operationId !== attempts[0].operationId,
        read.method(),
        read.url().endsWith('/' + attempts[1].operationId),
        await close.isDisabled(),
        windowWrites.length,
        commandWrites.length,
      ],
      [2, dismissal, true, true, 'GET', true, true, 0, 0],
    )
  })
}
