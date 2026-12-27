import { check } from './check.mjs'

export async function fallback(page, outcomes) {
  const result = new Map(outcomes)
  const single = JSON.stringify(['unit-turn', 'new'])
  for (const [id, kind] of [
    ['W17-091', 'ambiguous'],
    ['W17-092', 'missing-tail'],
    ['W17-093', 'old'],
    ['W17-094', 'wrong-turn'],
    ['W17-095', 'wrong-client'],
    ['W17-096', 'image'],
    ['W17-097', 'file'],
    ['W17-098', 'unknown'],
    ['W17-099', 'not-read'],
    ['W17-100', 'paged'],
    ['W17-101', 'seen'],
  ]) {
    check(id, [result.get(kind), result.get('ok')], [null, single])
  }
  const baseline = await page.evaluate(async () => {
    const m = window.model([
      { type: 'userMessage', id: 'previous', text: 'earlier' },
      { type: 'agentMessage', id: 'tail', text: 'prior' },
    ])
    const attempt = m.preview('pending')
    const first = m.visibleOutgoing.value[0]
    const before = [Array.from(first.baseline), first.after]
    const created = first.startedAtMs
    await m.replace([
      m.turn([
        { type: 'userMessage', id: 'previous', text: 'earlier' },
        { type: 'agentMessage', id: 'tail', text: 'prior' },
        m.item('new'),
      ]),
    ])
    const provisional = first.provisionalEcho
    attempt.refused()
    const refused = [
      first.state,
      first.text,
      first.startedAtMs === created,
      first.baseline.size,
      first.provisionalEcho ?? null,
    ]
    const start = []
    for (const options of [{}, { unread: true }, { cursor: 'more' }]) {
      const empty = window.model([], options)
      empty.preview('test')
      const row = empty.visibleOutgoing.value[0]
      start.push([row.baseline.size, row.after === null])
    }
    return { before, provisional, refused, start }
  })
  check(
    'W17-089',
    [baseline.before, baseline.provisional, baseline.start],
    [
      [[JSON.stringify(['unit-turn', 'previous'])], { turn: 'unit-turn', item: 'tail' }],
      single,
      [
        [0, true],
        [0, false],
        [0, false],
      ],
    ],
  )
  check('W17-117', baseline.refused, ['rejected', '相同', true, 0, null])
}
export function visible(state) {
  check('W17-085', [state.count, state.archived], [100, 0])
  check('W17-086', [state.hidden, state.ignored, state.reviewed], [0, 'submitting', ['unknown', true]])
  check('W17-087', [state.count, state.id, state.after[0]], [100, 'preview-2', 'preview-2'])
}
export function images(result) {
  check('W17-113', [result.before[1], result.before[2], result.incompatible[2]], [0, 5, 0])
  check('W17-116', [result.before, result.released, result.switched], [[1, 0, 5, 0], [0, 0, 5, 0], []])
}
export function readiness({ rows, log }) {
  const send = [true, false],
    both = [true, true],
    neither = [false, false]
  check(
    'W17-002',
    [rows[5], rows[6], rows[7], rows[17], rows[18], log],
    [neither, send, [false, true], neither, neither, []],
  )
  check('W17-003', rows[0], send)
  check('W17-004', rows[1], both)
  check('W17-005', [rows[3], rows[4]], [send, neither])
  check('W17-006', rows[8], neither)
  check('W17-007', rows[9], neither)
  check('W17-008', rows[2], neither)
  check('W17-009', rows[4], neither)
  check('W17-167', [rows[10], rows[11], rows[17]], [neither, send, neither])
  for (const [id, index] of [
    ['W17-056', 12],
    ['W17-057', 13],
    ['W17-058', 14],
    ['W17-059', 16],
  ]) {
    check(id, [rows[index], rows[11], rows[15], log], [neither, send, both, []])
  }
}
export function refused(rows) {
  for (const [id, name] of [
    ['W17-071', '待办不确定'],
    ['W17-072', '会话已脱离'],
    ['W17-073', '其他写入'],
    ['W17-073', '另一设备等待消息'],
  ]) {
    check(id, rows.find(([reason]) => reason === name)?.slice(1), [
      [2, true, true, true],
      '会话状态已变化，请刷新后重新操作。',
      0,
      'rejected',
      '未提交',
      null,
    ])
  }
  check(
    'W17-117',
    rows.map((row) => row.slice(3)),
    Array.from({ length: 6 }, () => [0, 'rejected', '未提交', null]),
  )
}
export function binding(result) {
  const exact = [[['turn', 'one'], 1, true]]
  const byName = new Map(result.map(([key, ...values]) => [key, values]))
  check('W17-110', byName.get('原位'), ['awaiting_confirmation', exact, exact])
  for (const [id, name, expected] of [
    ['W17-106', '离开窗口', []],
    ['W17-107', '其他操作占用', []],
    ['W17-114', '无编号', [[['turn', 'one'], 0, false]]],
    ['W17-115', '移至新位置', [[['turn', 'two'], 0, false]]],
  ]) {
    check(id, byName.get(name), ['awaiting_confirmation', exact, expected])
  }
}
