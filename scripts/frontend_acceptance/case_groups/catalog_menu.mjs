import { check } from './check.mjs'

// The all-actions area also runs with mouse and touch. The favorites area is
// exercised separately for each keyboard trigger.
function gesture(group, input, keys) {
  const offset = group === '常用操作' ? 4 : 0
  const order = offset ? ['Enter', 'Space'] : ['click', 'tap', 'Enter', 'Space']
  if (!['常用操作', '全部操作'].includes(group) || !order.includes(input)) throw new Error('菜单触发方式未知')
  return keys[offset + order.indexOf(input)]
}
function activation(group, input, action) {
  return [[group, action, true, input === 'tap' ? 'touch' : input === 'click' ? 'mouse' : 'keyboard']]
}
export async function copied(
  p,
  menu,
  archived,
  group,
  input,
  action,
  count,
  reads,
  copies,
  lifecycle,
  commands,
) {
  const [ids, text] = archived
    ? [['W10-063', 'W10-202', 'W10-302', 'W10-303', 'W10-320', 'W10-321'], 'created-1']
    : [
        [['W10-062', 'W10-201', 'W10-292', 'W10-293', 'W10-310', 'W10-311'], 'shared'],
        [
          ['W10-064', 'W10-203', 'W10-294', 'W10-295', 'W10-312', 'W10-313'],
          "codex resume --remote 'unix:///fixture/runtime/remote socket.sock' shared",
        ],
        [
          ['W10-065', 'W10-291', 'W10-296', 'W10-297', 'W10-314', 'W10-315'],
          'codex resume --remote unix:// shared',
        ],
      ][count - 1]
  const id = gesture(group, input, ids)
  const resume = count > 1
  const chain = resume
    ? ['/api/v2/targets/east/status', '/api/v2/targets/east/pending', '/api/v2/auth/session']
    : ['/api/v2/auth/session']
  const actual = reads.filter((path) => chain.includes(path))
  const notice = resume ? '已复制终端恢复命令' : '已复制会话 ID'
  check(
    id,
    [
      await p.evaluate(() => window.activated),
      action,
      actual,
      copies.length,
      copies.at(-1) === text,
      await menu.getByText(notice, { exact: true }).isVisible(),
      lifecycle.length,
      commands.length,
    ],
    [
      activation(group, input, resume ? 'copyResume' : 'copyId'),
      resume ? 'copyResume' : 'copyId',
      chain,
      count,
      true,
      true,
      0,
      0,
    ],
  )
}

// The confirmation and menu never coexist. Join their observations by page.
const dialogs = new WeakMap()
export async function opened(p, panel, action, cancel) {
  const text = await panel.innerText()
  const confirmation =
    action === 'rename'
      ? await panel.getByLabel('新名称', { exact: true }).inputValue()
      : action === 'unarchive'
        ? text.includes('仅恢复历史记录，不会自动开始任务')
        : text.includes('不可撤销') && (await cancel.evaluate((el) => document.activeElement === el))
  dialogs.set(p, [
    await panel.isVisible(),
    await panel.locator('strong').innerText(),
    await panel.locator('code').innerText(),
    confirmation,
  ])
}
export async function cancelled(p, menu, panel, archived, group, input, action, lifecycle, commands) {
  const ids = archived
    ? {
        rename: ['W10-290', 'W10-237', 'W10-304', 'W10-305', 'W10-322', 'W10-323'],
        unarchive: ['W10-072', 'W10-205', 'W10-306', 'W10-307', 'W10-324', 'W10-325'],
        delete: ['W10-074', 'W10-207', 'W10-308', 'W10-309', 'W10-326', 'W10-327'],
      }
    : {
        rename: ['W10-071', 'W10-204', 'W10-298', 'W10-299', 'W10-316', 'W10-317'],
        delete: ['W10-073', 'W10-206', 'W10-300', 'W10-301', 'W10-318', 'W10-319'],
      }
  const id = gesture(group, input, ids[action])
  const name = archived ? '归档样例' : '项目 A'
  const detail = dialogs.get(p)
  dialogs.delete(p)
  check(
    id,
    [
      await p.evaluate(() => window.activated),
      detail,
      await panel.count(),
      await menu.isVisible(),
      await menu.locator('.menu-context h2').innerText(),
      lifecycle.length,
      commands.length,
    ],
    [
      activation(group, input, action),
      [true, name, archived ? 'created-1' : 'shared', action === 'rename' ? name : true],
      0,
      true,
      name,
      0,
      0,
    ],
  )
}
