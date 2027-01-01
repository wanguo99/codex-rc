import { check } from './check.mjs'

export async function linked(p, reads) {
  const id = 'W24-446'
  check(
    id,
    [
      reads,
      new URL(p.url()).hash,
      await p.locator('.chat-heading').getByText('项目 B', { exact: true }).isVisible(),
    ],
    [[['fixture-device', undefined]], '', true],
  )
}
export async function device(dest, filter, attempts, writes) {
  if (dest.thread === 'older-id') return
  const id = dest.thread === null ? 'W24-461' : 'W24-451'
  check(id, [await filter.inputValue(), attempts, writes], [dest.target, [], []])
}
export async function directory(p, thread, filter, reads, result, writes, lifecycle) {
  const id = thread === 'older-id' ? 'W24-462' : 'W24-463'
  const matching = result.threads.filter((t) => t.id === thread).map((t) => [t.status, t.attached])
  const unsafe = reads.filter((s) => /\/(resume|transcript|messages)$/.test(s))
  check(
    id,
    [
      matching,
      await filter.inputValue(),
      await p.locator('.chat-heading h2').innerText(),
      unsafe,
      writes,
      lifecycle,
    ],
    [thread === 'older-id' ? [['notLoaded', false]] : [], 'west', 'Codex RC', [], [], []],
  )
}
export async function invalid(p, count, input) {
  const id = 'W24-445'
  check(id, [count, new URL(p.url()).hash, await input.inputValue()], [0, '', '保持不变'])
}
export async function expired(p, count, input) {
  const id = 'W24-448'
  check(
    id,
    [
      count,
      await p.locator('.chat-heading').getByText('项目 A', { exact: true }).isVisible(),
      await input.inputValue(),
    ],
    [1, true, '保持不变'],
  )
}
export async function retired(p, locked, reads) {
  const id = 'W24-449'
  check(
    id,
    [
      reads,
      await locked.isVisible(),
      await p.locator('.chat-heading').getByText('项目 B', { exact: true }).count(),
    ],
    [1, true, 0],
  )
}
export async function replaced(p, locked, reads) {
  const id = 'W24-444'
  check(id, [reads, await locked.isVisible(), new URL(p.url()).hash], [1, true, ''])
}
export async function initial(mode, p, calls, login, workspace) {
  const [id, visible] = {
    guest: ['W24-442', login],
    pending: ['W24-443', p.getByText('原设备仍已登录，请重试退出。')],
    invite: ['W24-441', workspace],
  }[mode]
  check(
    id,
    [
      await visible.isVisible(),
      new URL(p.url()).hash,
      calls.filter((s) => s.includes('notifications/open/')),
    ],
    [true, '', []],
  )
}
export async function empty(personal, categories) {
  const id = 'W24-338'
  check(
    id,
    [
      personal.settings.notifications,
      await Promise.all(categories.map((c) => c.isChecked())),
      personal.revision,
    ],
    [[], [false, false, false, false], 1],
  )
}
export async function remount(panel, requests, follow, categories) {
  const id = 'W24-223'
  check(
    id,
    [
      requests,
      await follow.isChecked(),
      await categories[1].isChecked(),
      await panel.getByRole('button', { name: '移除 Bark' }).isVisible(),
    ],
    [['GET', 'PUT', 'GET'], true, false, true],
  )
}
