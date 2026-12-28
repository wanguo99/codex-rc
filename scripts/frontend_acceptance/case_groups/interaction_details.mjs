import { check } from './check.mjs'

const chosen = (p) => p.locator('.option.chosen[aria-pressed="true"] span:nth-child(2)').allTextContents()
const choices = (p) => p.locator('.option-list .option span:nth-child(2)').allTextContents()
const mounted = async (p) => [
  await p.locator('details.request-approval-details[open]').count(),
  await p.locator('.request-full-body').count(),
]

export async function defaults(p, approval, emitted) {
  if (approval.key === 'synthetic-command') {
    check('W18-300', [await chosen(p), await mounted(p), await emitted(p)], [['允许本次'], [0, 0], []])
  }
  if (approval.key === 'synthetic-mcpTool') {
    check(
      'W18-301',
      [await chosen(p), await p.locator('.option.chosen').count(), await emitted(p)],
      [[], 0, []],
    )
    check(
      'W18-307',
      [await mounted(p), await p.locator('.request-reason').textContent(), await emitted(p)],
      [[1, 1], approval.reason, []],
    )
  }
}

export async function draft(p, id, emitted) {
  const state = [await chosen(p), await p.evaluate(() => window.props.draft.choice), await emitted(p)]
  const options = await choices(p)
  const all = ['拒绝', '拒绝并中断', '允许本次', '本会话内允许']
  if (id === 'changed') {
    check('W18-302', [state, options], [[[], undefined, []], all])
  } else if (id === 'saved') {
    check('W18-303', [state, options], [[['拒绝'], 'decline', []], all])
  } else if (id === 'focus') {
    check('W18-304', [state, options], [[['本会话内允许'], 'acceptForSession', []], all])
  } else if (id === 'reduced') {
    check(
      'W18-305',
      [state, options],
      [
        [['允许本次'], 'accept', []],
        ['拒绝', '拒绝并中断', '允许本次'],
      ],
    )
  } else if (id === 'incomplete') {
    check(
      'W18-306',
      [state, options],
      [
        [[], '', []],
        ['拒绝', '拒绝并中断'],
      ],
    )
  }
}

export async function direct(panel, request, windowWrites, i) {
  if (request.key !== 'synthetic-command') return
  await panel.locator('.request-full-body').waitFor()
  check(
    'W18-308',
    [await mounted(panel), await panel.getByLabel('命令完整内容').textContent(), windowWrites.length - i],
    [[1, 1], request.command, 0],
  )
}

export async function toggle(p, how, open, preview, emitted) {
  const summary = p.locator('.request-approval-details summary')
  const state = [
    await mounted(p),
    await summary.innerText(),
    await p.locator('.request-preview').allInnerTexts(),
    await chosen(p),
    await emitted(p),
  ]
  if (open) {
    const id = { click: 'W18-309', Enter: 'W18-310', Space: 'W18-311' }[how]
    check(id, state, [[1, 1], '收起详情', [], ['允许本次'], []])
  } else {
    const id = { click: 'W18-312', Enter: 'W18-313', Space: 'W18-314' }[how]
    check(id, state, [[0, 0], '查看详情', [preview], ['允许本次'], []])
  }
}

const cardViews = new WeakMap()
export async function card(p, request, emitted) {
  cardViews.set(request, [
    await choices(p),
    await p.locator('.option:enabled').count(),
    await p.getByText(/缺少有效的请求版本/).count(),
    await p.getByText(/超过完整展示上限/).count(),
    await emitted(p),
  ])
}

export async function compact(p, request, button, emitted) {
  // These fixtures supply the issued or absent versions. They exercise the
  // client guard and never claim to exercise issuance by either backend.
  const state = [
    ...cardViews.get(request),
    await button(p, '拒绝').isEnabled(),
    await button(p, '同意本次').count(),
    await emitted(p),
  ]
  cardViews.delete(request)
  const labels = ['拒绝', '拒绝并中断']
  const readonly = [labels, 0, 1, 0, [], false, 0, []]
  if (request.contextIssue === 'oversize') {
    check('W18-854', state, [labels, 0, 1, 1, [], false, 0, []])
  } else if (request.method === 'item/fileChange/requestApproval') {
    check('W18-853', state, readonly)
  } else if (!request.contextVersion) {
    check('W18-852', state, readonly)
  } else {
    check('W18-851', state, [
      labels,
      2,
      0,
      0,
      [
        ['answer', { choice: 'decline' }],
        ['answer', { choice: 'cancel' }],
      ],
      true,
      0,
      [],
    ])
  }
}

const previous = new WeakMap()
export async function original(p, net, perms) {
  previous.set(p, [await net.textContent(), await perms.textContent()])
}
export async function removed(p, net, perms, networkContext, permissions, changed, removeNetwork) {
  const json = (obj) => JSON.stringify(obj, null, 2)
  const state = [
    await mounted(p),
    previous.get(p),
    await net.allTextContents(),
    await perms.allTextContents(),
  ]
  if (removeNetwork) {
    check('W18-855', state, [[1, 1], [json(networkContext), json(permissions)], [], [json(changed)]])
    previous.set(p, [await net.count(), await perms.textContent()])
  } else {
    check('W18-856', state, [[1, 1], [0, json(changed)], [json(networkContext)], []])
    previous.delete(p)
  }
}
