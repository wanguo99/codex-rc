// Check decisions at the mock v2 boundary, including context/target binding.
// The isolated fixture never forwards these synthetic requests to a daemon.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const explicit = ['accept', 'acceptForSession', 'decline', 'cancel']
const once = ['accept', 'decline', 'cancel']
const kinds = [
  ['command', explicit, { command: '示例内容' }],
  ['writeStdin', explicit, { command: '合成终端输入' }],
  ['humanCommand', once, { command: '合成人工确认' }],
  ['network', once, { approvalKind: 'command', networkContext: { host: 'example.invalid' } }],
  [
    'file',
    explicit,
    {
      method: 'item/fileChange/requestApproval',
      approvalKind: undefined,
      fileChanges: 'fixture.txt',
      diff: '+ 合成内容',
    },
  ],
  [
    'permissions',
    ['accept', 'decline'],
    {
      method: 'item/permissions/requestApproval',
      approvalKind: undefined,
      permissions: { fileSystem: { read: ['/fixture'] } },
    },
  ],
  [
    'mcpTool',
    ['accept', 'acceptForSession', 'acceptAlways', 'cancel'],
    { method: 'mcpServer/elicitation/request' },
  ],
]
const button = (locator, name) => locator.getByRole('button', { name, exact: true })
const id = (number) => 'W18-' + String(number).padStart(3, '0')
const labels = {
  accept: '允许本次',
  acceptForSession: '本会话内允许',
  acceptAlways: '始终允许',
  decline: '拒绝',
  cancel: '拒绝并中断',
}

function present(ctx, [kind, options, payload], number) {
  const request = {
    key: 'approval-' + number,
    method: 'item/commandExecution/requestApproval',
    title: '合成审批 ' + number,
    submitted: false,
    approvalKind: kind,
    options,
    contextVersion: number.toString(16).padStart(64, '0'),
    ...payload,
  }
  ctx.controls.windowFixtures = { east: [], west: [request] }
  Object.assign(ctx.b, {
    needsAttention: true,
    blockingAttention: true,
    pendingKeys: [request.key],
    pendingCount: 1,
  })
  ctx.versions.west.revision++
  ctx.publish()
  return request
}

async function respond(ctx, surface, request, choice, gesture, before) {
  const { page, windowWrites, versions } = ctx
  const compact = surface === 'compact'
  const card = page.locator(
    surface === 'inline' ? '.inline-interaction .request-card' : '.interaction-window-stack .request-card',
  )
  const row = compact ? page.locator('.interaction-banner-actions') : card
  if (surface === 'expanded') await button(page, '查看详情').click()
  const label =
    request.approvalKind === 'mcpTool' && choice === 'cancel'
      ? '取消调用'
      : compact && choice === 'accept'
        ? '同意本次'
        : labels[choice]
  const option = button(row, label)
  await option.waitFor()
  assert.equal(await option.isEnabled(), true)
  const count = compact
    ? 1 +
      Number(request.options.includes('accept')) +
      Number(request.options.some((x) => x === 'cancel' || x === 'decline'))
    : request.options.length
  assert.equal(await row.locator(compact ? 'button' : 'button.option').count(), count)
  const trigger = gesture.endsWith('+Enter') ? row.locator('.option-list') : option
  if (gesture !== 'click') {
    await trigger.focus()
    assert.ok(await trigger.evaluate((el) => document.activeElement === el))
    if (!compact) assert.equal(await option.getAttribute('aria-pressed'), 'true')
  }
  assert.equal(windowWrites.length, before)
  const path = '/api/v2/targets/west/threads/shared/interactions/' + request.key + '/responses'
  const [response] = await Promise.all([
    page.waitForResponse((item) => item.url().endsWith(path)),
    gesture === 'click' ? option.click() : trigger.press(gesture),
  ])
  assert.equal(response.request().method(), 'POST')
  assert.equal(response.status(), 200)
  await row.waitFor({ state: 'detached' })
  assert.equal(windowWrites.length, before + 1)
  const { target, key, body } = windowWrites.at(-1)
  assert.equal(target, 'west')
  assert.equal(key, request.key)
  assert.equal(body.choice, choice)
  assert.equal(body.contextVersion, request.contextVersion)
  assert.equal(body.connectionEpoch, versions.west.epoch)
  assert.deepEqual(Object.keys(body).sort(), ['choice', 'connectionEpoch', 'contextVersion', 'operationId'])
  assert.equal(new Set(windowWrites.map((write) => write.body.operationId)).size, windowWrites.length)
}

async function series(ctx, surface, variant, first, steps) {
  ctx.updateAttention(false, undefined, false)
  ctx.page.setDefaultTimeout(10000)
  await loginWorkspace(ctx)
  if (surface === 'inline') await ctx.sessionRow('项目 B').click()
  let number = first
  for (const [choice, gesture] of steps) {
    const [kind, offered, payload] = variant
    // Compact Cancel is available only when the issuer did not offer Decline.
    const options =
      surface === 'compact' && choice === 'cancel' ? offered.filter((v) => v !== 'decline') : offered
    const request = present(ctx, [kind, options, payload], number)
    try {
      await respond(ctx, surface, request, choice, gesture, number - first)
    } catch (error) {
      error.message = id(number) + ' ' + surface + ' ' + choice + ' ' + gesture + ' ' + error.message
      throw error
    }
    number++
  }
  assert.equal(ctx.windowWrites.length, steps.length)
  assert.deepEqual(ctx.interactionWrites, [])
  assert.deepEqual(ctx.commandWrites, [])
}

function scenario(surface, variant, first, steps) {
  test(id(first) + '–' + id(first + steps.length - 1) + ' ' + surface + ' ' + variant[0], () =>
    withWorkspaceFixture((ctx) => series(ctx, surface, variant, first, steps), {
      personal: { revision: 1, settings: { autoInteractionPopup: surface !== 'inline' } },
    }),
  )
}
for (const [surface, start, end] of [
  ['expanded', 71, 142],
  ['inline', 143, 214],
  ['compact', 215, 271],
]) {
  let first = start
  for (const variant of kinds) {
    const actions = variant[1].filter(
      (v) => surface !== 'compact' || ['accept', 'decline', 'cancel'].includes(v),
    )
    const steps = actions.flatMap((choice) => ['click', 'Enter', 'Space'].map((key) => [choice, key]))
    scenario(surface, variant, first, steps)
    first += steps.length
  }
  assert.equal(first, end + 1)
}
for (const [surface, start] of [
  ['expanded', 886],
  ['inline', 918],
]) {
  const steps = ['Enter', 'Space'].flatMap((key) =>
    ['Shift', 'Control', 'Alt', 'Meta'].map((modifier) => [
      key === 'Enter' ? 'accept' : 'decline',
      modifier + '+' + key,
    ]),
  )
  scenario(surface, kinds[0], start, steps)
}
