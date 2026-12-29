// Each snapshot must be triggered by a real native report. No manual refresh.
import assert from 'node:assert/strict'
import { narrow, check, pair, fixture } from './registry_fixture.mjs'
import { reader, signal, exact, selectActive } from './plan_fixture.mjs'

const issue = {
  n501: '清单超过 500 个阶段，请合并相近阶段。',
  s4097: '阶段 1 超过 4096 个字符，请缩短说明。',
  excess: '阶段说明合计超过 200000 个字符，请精简清单。',
  empty: '没有收到有效的阶段列表。',
  spaces: '阶段 1 缺少有效内容。',
  status: '阶段 1 的状态无效。',
  malformed: '阶段 1 缺少有效内容。',
}
const limits = {
  n100: [100, 12],
  n101: [101, 12],
  n499: [499, 12],
  n500: [500, 12],
  s4096: [1, 4096],
  total: [50, 4000],
  recovery: [2, 12],
  repeat: [2, 12],
}

async function run(page, writes, activate) {
  const { plan, read, header, path } = await selectActive(page, activate)
  let prior = await read('plan', () => activate(header))
  assert.ok(prior.thread.attached && prior.thread.activeTurnId && !prior.plan)
  const rows = plan.getByLabel('本轮阶段', { exact: true }).locator('li')
  const progress = plan.getByRole('progressbar', { name: '已完成阶段', exact: true })
  const receipts = new Set()
  const names = [
    'n100',
    'n101',
    'n499',
    'n500',
    'n501',
    's4096',
    's4097',
    'total',
    'excess',
    'empty',
    'spaces',
    'status',
    'malformed',
    'recovery',
    'repeat',
  ]
  for (const name of names) {
    const current = await read('plan', () => signal(name))
    const id = current.thread.planReportId
    check(
      'W19-105.' + name,
      !!id && !receipts.has(id) && current.thread.activeTurnId === prior.thread.activeTurnId,
      '原生上报后自动读取同一活动轮次，逐次核对新上报编号 ' + name,
    )
    receipts.add(id)
    if (issue[name]) {
      await exact(plan, '计划未更新。' + issue[name]).waitFor()
      assert.equal(current.planIssue, issue[name])
      assert.deepEqual(current.plan, prior.plan)
      assert.equal(current.planConfirmedAt, prior.planConfirmedAt)
    } else {
      const [count, size] = limits[name]
      await exact(plan, '已完成 ' + (count - 1) + ' / ' + count).waitFor()
      assert.equal(await plan.getByText(/^计划未更新。/).count(), 0)
      assert.ok(!current.planIssue && current.planConfirmedAt > 0)
      assert.equal(current.plan.turnId, current.thread.activeTurnId)
      assert.equal(current.plan.steps.length, count)
      for (const [i, row] of current.plan.steps.entries()) {
        assert.equal(row.step, String(i + 1).padStart(size - 1, '段') + '🔎')
        assert.equal(row.status, i + 1 === count ? 'inProgress' : 'completed')
      }
    }
    const expected = current.plan.steps
    const layout = await rows.evaluateAll((elements) =>
      elements.map((row) => [row.value, row.querySelector('p').textContent]),
    )
    assert.deepEqual(layout, expected.map(({ step }, i) => [i + 1, step]).reverse())
    check(
      'W19-108.' + name,
      (await progress.getAttribute('max')) === String(expected.length) &&
        (await progress.getAttribute('value')) === String(expected.length - 1) &&
        (await rows.getByText('阶段 ' + expected.length, { exact: true }).count()) === 1,
      (issue[name] ? '异常原因、原表、确认时间与画面保持 ' : '核对每行文本、顺序与进度 ') + name,
    )
    if (name === 'repeat') {
      check(
        'W19-778.repeat',
        prior.thread.planRevision === current.thread.planRevision &&
          prior.thread.planReportId !== id &&
          !writes.includes(path + '/messages'),
        '同一内容重报只更新上报号，未发送消息',
      )
    }
    prior = current
  }
}

await pair(() => fixture(narrow, run, reader.permit))
