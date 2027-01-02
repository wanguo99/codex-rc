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
  await stage('complete')
  check(
    'INT.completion.dedup',
    both.every((p) => !p.streams.at(-1).closed),
    '服务已核对两次完成事件和唯一一次模拟投递',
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
