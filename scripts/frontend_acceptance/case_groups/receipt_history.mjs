import { check } from './check.mjs'
const button = (root, name) => root.getByRole('button', { name, exact: true })

export async function initial(p, target, only, reads) {
  check('W21-011', [await target.inputValue(), reads.length, reads[0][0]], ['east', 1, 'east'])
  check('W21-022', [await only.isChecked(), reads[0][1]], [true, { threadId: 'fixture' }])
  check(
    'W21-028',
    [
      await p.getByText('暂无操作记录。', { exact: true }).isVisible(),
      await p.locator('.operation-history-item').count(),
      await p.getByRole('alert').count(),
    ],
    [true, 0, 0],
  )
}
export async function filterBy(state, field, reads) {
  const id = {
    '': 'W21-015',
    submitting: 'W21-016',
    awaiting_confirmation: 'W21-017',
    confirmed: 'W21-018',
    rejected: 'W21-019',
    unknown: 'W21-020',
  }[state]
  check(
    id,
    [await field.inputValue(), reads.at(-1)],
    [state, ['east', { threadId: 'fixture', ...(state ? { state } : {}) }]],
  )
}
export async function clear(target, input, refresh, reads, before) {
  check(
    'W21-013',
    [await target.inputValue(), await input.count(), await refresh.isDisabled(), reads.length - before],
    ['', 0, true, 0],
  )
}
export async function switchTarget(target, input, only, reads) {
  check(
    'W21-012',
    [await target.inputValue(), await input.inputValue(), await only.count(), reads.at(-1)],
    ['west', '', 0, ['west', {}]],
  )
}

export async function invalid(input, value, reads) {
  check(
    'W21-052',
    [await input.inputValue(), await input.evaluate((el) => el.validity.patternMismatch), reads.length],
    [value, true, 2],
  )
}
export async function typeId(input, lookup, id, reads) {
  check(
    'W21-051',
    [
      await input.inputValue(),
      await input.evaluate((el) => el.validity.valid),
      await lookup.isEnabled(),
      reads.length,
    ],
    [id, true, true, 2],
  )
}
export async function find(method, input, reads, id) {
  check(
    method === 'Enter' ? 'W21-054' : 'W21-053',
    [await input.inputValue(), reads.at(-1), reads.length],
    [id, ['east', { operationId: id }], method === 'Enter' ? 3 : 4],
  )
}
export function repeat(reads, id, n) {
  check('W21-055', [reads.length, reads.at(-1)], [n, ['east', { operationId: id }]])
}
export function refresh(reads, id, n) {
  check('W21-023', [reads.length - n, reads.at(-1)], [1, ['east', { operationId: id }]])
}
export async function list(input, filter, reads) {
  check(
    'W21-056',
    [await input.inputValue(), await filter.inputValue(), reads.at(-1)],
    ['', 'confirmed', ['east', { threadId: 'fixture', state: 'confirmed' }]],
  )
}

export async function label(row, i, names, status) {
  const w = {
    create: 'W21-031',
    resume: 'W21-032',
    rename: 'W21-033',
    archive: 'W21-034',
    unarchive: 'W21-035',
    delete: 'W21-036',
    message: 'W21-037',
    interrupt: 'W21-038',
    interaction: 'W21-039',
    settings: 'W21-040',
    permissions: 'W21-041',
    goal: 'W21-042',
    plan_tool: 'W21-043',
    plan_release: 'W21-044',
    queue_add: 'W21-045',
    queue_update: 'W21-046',
    queue_delete: 'W21-047',
    queue_reorder: 'W21-048',
    queue_start: 'W21-049',
    future_action: 'W21-050',
  }
  const [action, expected] = Object.entries(names)[i]
  const [state, caption] = Object.entries(status)[i % 5]
  const cells = await row.locator('code,span,small').allTextContents()
  check(
    w[action],
    [cells, await row.getByRole('button').count()],
    [[String(i).padStart(32, '0'), caption, expected], Number(state === 'unknown')],
  )
}

export async function more(rows, load, reads) {
  const query = ['east', { threadId: 'fixture', cursor: 'second' }]
  check(
    'W21-024',
    [reads.slice(-2), await rows.locator('span').allTextContents(), await load.count()],
    [[query, query], ['已确认', '已拒绝'], 0],
  )
}
export function closed(way, events) {
  const [id, count] = { close: ['W21-078', 1], escape: ['W21-079', 2], outside: ['W21-080', 3] }[way]
  check(
    id,
    events,
    Array.from({ length: count }, () => ['close']),
  )
}
export async function waiting(composer, request) {
  check(
    'W21-001',
    [
      await composer.getByText(/正在等待操作回执/).isVisible(),
      await composer.locator('.receipt-id').innerText(),
      await button(composer, '核对操作').isDisabled(),
    ],
    [true, request.operationId, true],
  )
}
