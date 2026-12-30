// The two pages can read, but neither arms an answer. A synthetic terminal finishes first.
import {
  client,
  completeIndex,
  open,
  cleared,
  peersAgree,
  stage,
  until,
} from './interaction_pair.mjs'
import { narrow, pair, check } from './registry_fixture.mjs'

// Explicit H052 reads by the two logged-in devices. No notification subscription is installed.
async function status(p, expected) {
  return until(() =>
    p.page.evaluate(
      async ({ url, device, target, thread, epoch, expected }) => {
        const response = await fetch(url, {
          headers: { 'X-RC-Device': device },
          redirect: 'error',
          cache: 'no-store',
        })
        if (!response.ok) throw Error('H052 read failed')
        const data = await response.json()
        if (data.targetId !== target || data.epoch !== epoch) throw Error('H052 scope changed')
        const rows = data.threads.filter((t) => t.id === thread)
        if (rows.length !== 1) return false
        const [t] = rows
        return (
          t.attached &&
          t.status === expected &&
          (expected === 'idle' ? !t.activeTurnId : !!t.activeTurnId) &&
          !t.pendingUncertain &&
          t.pendingCount === 0 &&
          t.pendingKeys.length === 0
        )
      },
      {
        url: p.base + '/active-threads',
        device: p.device,
        target: p.target,
        thread: p.thread,
        epoch: p.epoch,
        expected,
      },
    ),
  )
}

async function observe(a, b) {
  const both = [a, b]
  check(
    'INT.completion.scope',
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.target === b.target &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      peersAgree(a.first, b.first) &&
      a.first.method === 'item/commandExecution/requestApproval',
    '两设备看见同一作用域的待审批项',
  )
  await Promise.all(both.map(open))
  const initial = await Promise.all(
    both.map((p) =>
      completeIndex(p, (v) => v.items.length === 1 && v.items[0].pendingKeys[0] === p.first.key),
    ),
  )
  check(
    'INT.completion.waiting',
    initial.every((v) => v.items[0].pendingCount === 1),
    '两端仍有同一项',
  )
  await stage('observe')
  const before = both.map((p) => p.indices.length)
  await stage('resolve')
  await cleared(a, b)
  await Promise.all(
    both.map(async (p, i) => {
      await until(() => p.indices.length > before[i])
      await completeIndex(p, (v) => v.items.length === 0)
    }),
  )
  check(
    'INT.completion.resolved',
    both.every((p) => !p.outgoing.length),
    '终端处理后两端撤卡，无网页作答',
  )
  const active = await Promise.all(both.map((p) => status(p, 'active')))
  check('INT.completion.active', active.every(Boolean), '待办撤下后，两端仍观察到当前运行轮次')
  await stage('complete')
  const idle = await Promise.all(both.map((p) => status(p, 'idle')))
  check(
    'INT.completion.idle',
    idle.every(Boolean) && both.every((p) => !p.streams.at(-1).closed),
    '两端以各自设备读取原会话为空闲，待办数为零，订阅仍在',
  )
  await cleared(a, b)
  await stage('finish')
  check(
    'INT.completion.noAnswer',
    both.every((p) => !p.outgoing.length && !p.writes.some((url) => url.endsWith('/responses'))),
    '两端无作答接口调用，重复完成未恢复待办',
  )
}

await pair(() => client(false, (a) => client(narrow, (b) => observe(a, b))))
