import { check } from './check.mjs'

export function local({ base, old, scoped, current, invalid, saved }) {
  const init = 'W24-106'
  check(init, base, {
    theme: 'dark',
    width: 348,
    chatWidth: 90,
    railPinned: false,
    sessionSort: 'recent',
    statusFields: [
      'model',
      'effort',
      'git',
      'context',
      'quota',
      'connection',
      'permission',
      'resetTime',
      'resetCountdown',
    ],
    autoInteractionPopup: true,
    syncReading: true,
    confirmSystemPaste: true,
    terminalPasteEnter: true,
    notifications: ['approval', 'question', 'complete', 'failure'],
    renderAllMessages: false,
    pushFollowsPopup: false,
    sessionMenuOrder: [
      'pin',
      'rename',
      'mute',
      'copyId',
      'search',
      'details',
      'plan',
      'goal',
      'children',
      'copyResume',
      'unarchive',
      'delete',
    ],
    sessionMenuActions: ['plan', 'goal', 'children', 'copyResume'],
    mutedSessions: [],
    planStageOrder: 'reverse',
    chatSwipeLeft: 'plan',
    chatButtons: ['plan', 'terminal', 'planMode'],
  })
  const palette = 'W24-107'
  check(palette, [old.theme, old.width, current.theme, saved], ['dark', 480, 'system', [2, 'light']])
  const views = [scoped, current, old, invalid]
  const width = 'W24-109'
  check(
    width,
    views.map((v) => v.width),
    [240, 334, 480, 348],
  )
  const chat = 'W24-110'
  check(
    chat,
    views.map((v) => v.chatWidth),
    [100, 75, 50, 90],
  )
  const fields = 'W24-111'
  check(fields, [old.statusFields, invalid.statusFields], [['git', 'quota'], base.statusFields])
  const switches = 'W24-112'
  check(
    switches,
    [old, current].map((v) => [
      v.railPinned,
      v.renderAllMessages,
      v.syncReading,
      v.confirmSystemPaste,
      v.terminalPasteEnter,
    ]),
    [
      [false, false, true, true, true],
      [false, true, false, false, false],
    ],
  )
  const notices = 'W24-114'
  check(notices, [old.notifications, invalid.notifications], [['complete', 'failure'], base.notifications])
}
export async function empty(order) {
  const fields = 'W24-111'
  check(fields, await order(), [])
}
export function recover(k, result) {
  const id = { invalid: 'W24-108', corrupt: 'W24-116', fallback: 'W24-117' }[k]
  const value = result[k]
  check(
    id,
    [value.theme, value, value === result.base, value.statusFields === result.base.statusFields],
    ['dark', result.base, false, false],
  )
}
export function restore(view) {
  const id = 'W24-119'
  check(
    id,
    [view.anon, view.invalid, view.valid, view.cleared],
    [[1, 'dark'], 'dark', ['light', '#ff99cc', 'light'], [{ other: 1, rcDevice: 'test' }, 'dark']],
  )
}
export function scopes(v) {
  const claimed = 'W24-128'
  check(claimed, [v.claimed, v.a, v.d], ['1', [370, 88], [370, 88]])
  const user = 'W24-130'
  check(
    user,
    [v.a, v.b],
    [
      [370, 88],
      [348, 90],
    ],
  )
  const space = 'W24-131'
  check(
    space,
    [v.c, v.d],
    [
      [348, 90],
      [370, 88],
    ],
  )
  const revised = 'W24-132'
  check(revised, [v.cached, v.revised], [410, [[348, 69], null, 'system']])
  const initial = 'W24-133'
  check(
    initial,
    [v.zero, v.blocked],
    [
      [[348, 90], null],
      [348, 90],
    ],
  )
}
export function stale({ waiting, held, stale, blocked, fresh, panel, end }) {
  const message = '正在重新核对勿扰设置，暂缓新提醒。'
  const retry = 'W24-145'
  check(retry, [waiting[0], held[0], held[3], stale[0], fresh[0]], [2, 2, message, 3, 4])
  const old = 'W24-144'
  check(
    old,
    [stale.slice(2, 6), fresh.slice(2, 6)],
    [
      [null, message, true, false],
      [4, '', true, true],
    ],
  )
  const refused = 'W24-147'
  check(refused, [blocked, panel, end[0], end[3]], [false, false, 4, '其他设备已修改设置，请重新打开设置。'])
}
export function prepare({ records, ignored, latest, saving, end }) {
  const visible = 'W24-136'
  check(
    visible,
    [ignored, records.slice(0, 3).map((r) => r[0]), latest.slice(0, 3)],
    [1, ['GET', 'GET', 'GET'], [3, true, 3]],
  )
  const single = 'W24-139'
  check(single, [latest[0], records[3][1].revision, saving, end.slice(0, 3)], [3, 3, [4, true], [5, true, 4]])
}
