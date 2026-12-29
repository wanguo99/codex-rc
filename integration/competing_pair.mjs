// Run only with the pinned synthetic fixtures. No browser response is synthesized.
import assert from 'node:assert/strict'
import { button, check, narrow, pair } from './registry_fixture.mjs'
import { cleared, client, ids, open, peersAgree, stage, submit } from './interaction_pair.mjs'

async function race(a, b) {
  check(
    'INT.competition.scope',
    a.device &&
      b.device &&
      a.device !== b.device &&
      a.thread === b.thread &&
      a.epoch === b.epoch &&
      a.target === b.target &&
      peersAgree(a.first, b.first) &&
      a.first.method === 'item/commandExecution/requestApproval',
    '两个独立设备登录同一账号，核实目标、代次、会话和审批键',
  )
  await Promise.all([open(a), open(b)])
  const barrier = Promise.withResolvers()
  let held = 0
  async function releaseBoth() {
    // submit() has checked each key, context version, epoch, operation ID and payload.
    if (++held === 2) barrier.resolve()
    await barrier.promise
    assert.equal(ids.size, 2)
  }
  async function decide(peer) {
    const url = peer.path + '/interactions/' + encodeURIComponent(peer.first.key) + '/responses'
    const [response] = await Promise.all([
      peer.page.waitForResponse((r) => r.request().method() === 'POST' && r.url() === url),
      submit(
        peer,
        peer.first,
        { choice: 'decline' },
        () => peer.activate(button(peer.dock, '拒绝')),
        releaseBoth,
      ),
    ])
    const data = await response.json()
    assert.equal(peer.outgoing.length, 1)
    if (response.status() === 409 && data.phase === 'before_dispatch' && data.nextAction === 'correct') {
      return 'conflict'
    }
    assert.equal(response.status(), 200)
    assert.equal(data.operationId, peer.outgoing[0].operationId)
    assert.equal(data.threadId, peer.thread)
    assert.equal(data.targetId, peer.target)
    assert.equal(data.action, 'interaction')
    assert.equal(data.reviewed, false)
    assert.ok(['confirmed', 'awaiting_confirmation', 'rejected'].includes(data.state))
    return data.state
  }
  const outcomes = await Promise.all([decide(a), decide(b)])
  const winner = outcomes.filter((v) => v === 'confirmed' || v === 'awaiting_confirmation')
  const loser = outcomes.filter((v) => v === 'rejected' || v === 'conflict')
  check(
    'INT.competition.receipts',
    held === 2 && winner.length === 1 && loser.length === 1,
    '两个不同的操作号均在放行前被拦下，同时放行后只有一个被受理',
  )
  await cleared(a, b)
  await stage('declined')
  check(
    'INT.competition.' + winner[0] + '.' + loser[0],
    ids.size === 2 && a.outgoing.length === 1 && b.outgoing.length === 1,
    '两端浮窗和红点已消失，原生只收到一条拒绝，无自动重试',
  )
}

await pair(() => client(false, (a) => client(narrow, (b) => race(a, b))))
