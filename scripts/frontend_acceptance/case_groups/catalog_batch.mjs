import { check } from './check.mjs'
async function state(item, checkbox, peer, life, preferences) {
  return [
    await item.getAttribute('aria-pressed'),
    await item.getAttribute('aria-current'),
    await checkbox.isChecked(),
    await peer.isDisabled(),
    await peer.isChecked(),
    life.length,
    preferences.length,
  ]
}
const expected = (on) => [String(on), null, on, on, false, 0, 0]

export async function opened(mobile, select, ...args) {
  if (!mobile) return
  check(
    'W10-185',
    [await select.isVisible(), await args[1].isEnabled(), await state(...args)],
    [true, true, expected(false)],
  )
}
export async function row(key, on, ...args) {
  const [add, remove] = {
    click: ['W10-171', 'W10-175'],
    Enter: ['W10-172', 'W10-176'],
    Space: ['W10-173', 'W10-177'],
    tap: ['W10-174', 'W10-178'],
  }[key]
  check(on ? add : remove, await state(...args), expected(on))
}
export async function blocked(key, ...args) {
  if (key === 'Enter') {
    check('W10-183', await state(...args), expected(true))
  }
}
export async function mark(mobile, on, ...args) {
  const [add, remove] = mobile ? ['W10-180', 'W10-182'] : ['W10-179', 'W10-181']
  check(on ? add : remove, await state(...args), expected(on))
}

export async function choice(kind, options, mine, other, writes) {
  if (kind === 'seen') return
  const id = kind === 'pin' ? 'W10-135' : 'W10-136'
  check(
    id,
    [
      await options.inputValue(),
      await mine.isChecked(),
      await mine.isEnabled(),
      await other.isDisabled(),
      writes.length,
    ],
    [kind, true, true, true, 0],
  )
}
export async function saved(kind, body, before, mine, writes) {
  if (kind === 'seen') return
  const [id, pins] = kind === 'pin' ? ['W10-145', ['shared', 'hidden']] : ['W10-146', ['hidden']]
  check(
    id,
    [body.revision, body.data.pins, body.data.seen, await mine.isChecked(), writes.length],
    [before, pins, { hidden: 'legacy' }, false, 0],
  )
}
export async function capacity(p, action) {
  const count = (q) => p.locator('.thread-entry input' + q).count()
  check(
    'W10-140',
    [await action.inputValue(), await count(':checked:enabled'), await count(':disabled:not(:checked)')],
    ['archive', 20, 2],
  )
}
export function preferenceLimit(verdicts) {
  check('W10-140', [verdicts[0][1].startsWith('请选择'), verdicts[1]], [true, 100])
}

export async function results(region, post, writes) {
  const labels = [
    ['W10-159', '尚未开始'],
    ['W10-160', '提交中'],
    ['W10-161', '等待确认'],
    ['W10-162', '结果未知 · 已人工核对'],
  ]
  for (const [i, [id, label]] of labels.entries()) {
    const result = region.locator('li').nth(i)
    const ids = await result.locator('code').allTextContents()
    check(
      id,
      [await result.filter({ hasText: label }).isVisible(), ids, writes],
      [true, i === 3 ? [] : [post.items[i].operationId], 1],
    )
  }
}
export function reports(panels, posts) {
  check(
    'W10-162',
    panels.map((r) => [r.id, r.summary.endsWith('待核对 1 · 已人工核对 1'), r.ids]),
    [...posts].reverse().map((post) => [post.batchId, true, [post.items[0].operationId]]),
  )
}
export function retired(name, state) {
  const id = { archive: 'W10-167', unarchive: 'W10-168', delete: 'W10-169' }[name]
  check(
    id,
    [state.effects, state.rows, state.drafts[0], state.outgoing.length],
    [
      ['forget east first one', 'reset'],
      [['two'], ['one', 'two'], ['one', 'two']],
      name === 'delete' ? '' : 'sample',
      name === 'delete' ? 3 : 4,
    ],
  )
}

export async function touchSave(p, action, prefs, response, writes) {
  if (action === 'seen') return
  const [id, pinned] = action === 'pin' ? ['W10-220', true] : ['W10-221', false]
  const pins = response.request().postDataJSON().data.pins
  check(
    id,
    [
      response.status(),
      pins.includes('shared'),
      prefs.east.data.pins.includes('shared'),
      await p.locator('.thread-entry input:checked').count(),
      writes.length,
    ],
    [200, pinned, pinned, 0, 0],
  )
}
export async function touchConfirm(action, filter, entry, writes) {
  const [id, index] = {
    archive: ['W10-223', 0],
    unarchive: ['W10-224', 1],
    delete: ['W10-225', 2],
  }[action]
  const { target, body } = writes[index]
  const rows = body.items.map((item) => [item.threadId, item.archived])
  check(
    id,
    [target, body.action, body.confirmed, body.connectionEpoch, rows, writes.length, await entry.count()],
    ['west', action, true, 'west-epoch', [['created-1', filter === 'archived']], index + 1, 0],
  )
}
export async function archived(mobile, select, confirm, sent) {
  const actions = await select.locator('option').evaluateAll((entries) => entries.map((el) => el.value))
  check(
    mobile ? 'W10-239' : 'W10-238',
    [actions, await select.inputValue(), await confirm.isEnabled(), sent.length],
    [['unarchive', 'delete', 'pin', 'unpin', 'seen'], 'delete', true, 0],
  )
}
export async function removed(mobile, sent, row, life, commands) {
  const [body] = sent
  const entries = body.items.map((i) => [i.threadId, i.archived]).sort()
  const unique = new Set(body.items.map((i) => i.operationId)).size
  check(
    mobile ? 'W10-241' : 'W10-240',
    [
      body.action,
      body.confirmed,
      body.connectionEpoch,
      entries,
      unique,
      sent.length,
      await row.count(),
      life.length,
      commands.length,
    ],
    [
      'delete',
      true,
      'west-epoch',
      [
        ['created-1', true],
        ['created-2', true],
      ],
      2,
      1,
      0,
      0,
      0,
    ],
  )
}
