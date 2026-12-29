import assert from 'node:assert/strict'
import test from 'node:test'
import { panel } from '../tasks/panel.mjs'

const step = { step: '保留上一份清单', status: 'inProgress' }
const plan = { turnId: 'first', steps: [step] }
const initial = { plan, planReportId: 'initial' }

async function pending(t) {
  const page = await panel(t)
  page.setDefaultTimeout(5000)
  await page.evaluate(async (initial) => {
    const { props, update, resolve, writes, reads } = task
    props.requestPlan = (scope, text, signal, kind) =>
      new Promise((done) => {
        writes.push({ kind, scope, text })
        task.finish = done
      })
    await update({
      activeTurnId: 'first',
      status: 'active',
      collaborationMode: 'default',
      planReportId: initial.planReportId,
    })
    await resolve(reads.length - 1, initial)
    task.publish = async (patch, data) => {
      const before = reads.length
      await update(patch)
      if (reads.length !== before + 1) throw new Error('Expected one refreshed plan')
      if (data) await resolve(before, data)
    }
    task.unavailable = async () => {
      const { ApiError } = await import('/src/adapters/http/client.ts')
      reads.at(-1).reject(new ApiError('服务暂时不可用', 503))
    }
  }, initial)
  const request = page.locator('.plan-request')
  const waiting = page.getByText('已发送，等待 Codex 上报阶段清单。', { exact: true })
  const sent = async () => {
    await request.click()
    await page.evaluate(() => task.finish(''))
    await waiting.waitFor()
    assert.ok(await request.isDisabled())
  }
  return { page, request, waiting, sent }
}

test('FE13.5 W19-105/356/358/778 a known report missed by a transient read cannot confirm the next request', async (t) => {
  const { page, sent, request, waiting } = await pending(t)
  await page.evaluate(async () => {
    await task.publish({ planReportId: 'known' })
    await task.unavailable()
  })
  await page.getByRole('alert').waitFor()
  assert.equal(await page.getByLabel('已完成阶段').getAttribute('value'), '0')
  await sent()
  await page.getByRole('button', { name: '刷新', exact: true }).click()
  await page.evaluate((plan) => task.resolve(task.reads.length - 1, { plan, planReportId: 'known' }), plan)
  assert.ok(await waiting.isVisible(), await page.locator('.plan-controls').innerText())
  assert.ok(await request.isDisabled())
  await page.evaluate(
    (plan) => task.publish({ planReportId: 'after' }, { plan, planReportId: 'after' }),
    plan,
  )
  assert.ok(await page.getByText(/阶段和进度未变/).isVisible())
  assert.ok(await request.isEnabled())
  assert.equal(await page.evaluate(() => task.writes.length), 1)
})

test('FE13.5 W19-105/356/358 reconnect recovers a failed read, without re-sending the message', async (t) => {
  const { page, sent, request, waiting } = await pending(t)
  await sent()
  await page.evaluate(async () => {
    await task.publish({ planReportId: 'missed' })
    await task.unavailable()
  })
  await page.getByRole('alert').waitFor()
  assert.ok(await waiting.isVisible())
  const before = await page.evaluate(() => task.reads.length)
  await page.evaluate(() => window.dispatchEvent(new Event('codex-rc:read-connection-restored')))
  await page.waitForFunction((before) => task.reads.length > before, before, { timeout: 2000 })
  assert.equal(await page.evaluate(() => task.reads.length), before + 1)
  await page.evaluate(({ before, plan }) => task.resolve(before, { plan, planReportId: 'missed' }), {
    before,
    plan,
  })
  assert.equal(await page.getByRole('alert').count(), 0)
  assert.ok(await page.getByText(/阶段和进度未变/).isVisible())
  assert.ok(await request.isEnabled())
  assert.equal(await page.evaluate(() => task.writes.length), 1)
})

test('FE13.5 W19-356/358/777 incomplete active controls cannot mean that the turn ended', async (t) => {
  const { page, sent, request, waiting } = await pending(t)
  await sent()
  const before = await page.evaluate(() => task.reads.length)
  await page.evaluate(() => task.update({ status: 'active', activeTurnId: null, canSend: false }))
  assert.ok(await waiting.isVisible(), await page.locator('.plan-controls').innerText())
  assert.equal(await page.evaluate(() => task.reads.length), before)
  await page.evaluate(() => task.update({ status: 'active', activeTurnId: 'first', canSend: true }))
  assert.ok(await request.isDisabled())
  await page.evaluate(() => task.update({ status: 'idle', activeTurnId: null }))
  assert.equal(await page.evaluate(() => task.reads.length), before + 1)
  await page.evaluate(({ before, initial }) => task.resolve(before, initial), { before, initial })
  assert.ok(await page.getByText(/本轮已结束，未收到/).isVisible())
  assert.ok(await request.isEnabled())
  assert.equal(await page.evaluate(() => task.writes.length), 1)
})

test('FE13.5 W19-356/358/778 a report from a replacement turn arriving before the receipt never confirms the first', async (t) => {
  const { page, request } = await pending(t)
  await request.click()
  await page.evaluate(async (plan) => {
    await task.publish(
      { activeTurnId: 'second', planReportId: 'other' },
      { plan: { ...plan, turnId: 'second' }, planReportId: 'other', lastPlan: plan },
    )
    task.finish('')
  }, plan)
  assert.equal(await page.getByText(/已收到本轮清单|已发送，等待/).count(), 0)
  assert.ok(await request.isEnabled())
  await request.click()
  await page.evaluate(async () => {
    await task.update({ collaborationMode: 'plan', activeTurnId: null, status: 'idle' })
    task.finish('')
  })
  assert.equal(await page.getByText(/已收到本轮清单|已发送，等待/).count(), 0)
  assert.equal(await request.innerText(), '更新方案')
  assert.equal(await page.locator('.regenerate').count(), 0)
  assert.deepEqual(await page.evaluate(() => task.writes.map((w) => w.kind)), ['steps', 'steps'])
})

test('FE13.5 W19-349/356/778 an idle start cannot be acknowledged by a delayed report for the previous turn', async (t) => {
  const { page, request, waiting, sent } = await pending(t)
  await page.evaluate(() => task.update({ status: 'idle', activeTurnId: null }))
  await sent()
  assert.equal(await request.getAttribute('title'), '发消息整理阶段清单')
  assert.match(await page.evaluate(() => task.writes[0].text), /只核对进度，不启动开发/)
  await page.evaluate(
    (plan) => task.publish({ planReportId: 'old-delayed' }, { planReportId: 'old-delayed', plan }),
    plan,
  )
  assert.ok(await waiting.isVisible(), await page.locator('.plan-controls').innerText())
  assert.ok(await request.isDisabled())
  await page.evaluate(async (plan) => {
    await task.publish({ status: 'active', activeTurnId: 'new', planReportId: null }, { lastPlan: plan })
    await task.publish(
      { planReportId: 'new-report' },
      { planReportId: 'new-report', plan: { ...plan, turnId: 'new' }, lastPlan: plan },
    )
  }, plan)
  assert.ok(await page.getByText(/阶段和进度未变/).isVisible())
  assert.ok(await request.isEnabled())
  assert.equal(await page.evaluate(() => task.writes.length), 1)
})

test('FE13.5 W19-105/356/358 restoration never repeats an in-flight read or retries a denial', async (t) => {
  const { page, sent } = await pending(t)
  await sent()
  await page.evaluate(async () => {
    task.restore = () => window.dispatchEvent(new Event('codex-rc:read-connection-restored'))
    await task.publish({ planReportId: 'unreadable' })
    await task.unavailable()
  })
  await page.getByRole('alert').waitFor()
  const before = await page.evaluate(() => task.reads.length)
  await page.evaluate(async () => {
    task.restore()
    await window.Vue.nextTick()
    task.restore()
  })
  assert.equal(await page.evaluate(() => task.reads.length), before + 1)
  await page.evaluate((before) => task.reject(before, '已撤销权限'), before)
  await page.getByText('已撤销权限', { exact: true }).waitFor()
  await page.evaluate(() => task.restore())
  assert.equal(await page.evaluate(() => task.reads.length), before + 1)
  assert.equal(await page.locator('.plan-request, .plan-overview, .plan-steps').count(), 0)
  assert.equal(await page.evaluate(() => task.writes.length), 1)
})

test('FE13.5 W19-772/773/775/778 Plan generation and revision track only proposal receipts in either order', async (t) => {
  const { page, request } = await pending(t)
  await page.evaluate(() =>
    task.publish({ status: 'idle', activeTurnId: null, collaborationMode: 'plan', planReportId: null }, {}),
  )
  assert.equal(await request.innerText(), '生成方案')
  await request.click()
  await page.evaluate(() => task.finish(''))
  const waiting = page.getByText('已发送，等待 Codex 回复', { exact: true })
  await waiting.waitFor()
  await page.evaluate(
    (plan) => task.publish({ planRevision: 'steps', planReportId: 'steps' }, { plan, planReportId: 'steps' }),
    plan,
  )
  assert.ok(await waiting.isVisible())
  assert.ok(await request.isDisabled())
  await page.evaluate(async () => {
    task.proposal = (revision) =>
      task.publish(
        { proposalRevision: revision },
        {
          proposal: {
            revision,
            text: '讨论方案 ' + revision,
            turnId: 'draft',
            itemId: revision,
            truncated: false,
          },
        },
      )
    await task.proposal('first')
  })
  assert.ok(await waiting.isHidden())
  assert.equal(await request.innerText(), '更新方案')
  await request.click()
  await page.evaluate(() => task.proposal('revised'))
  assert.ok(await request.isDisabled())
  await page.evaluate(() => task.finish(''))
  await page.getByText('讨论方案 revised', { exact: true }).waitFor()
  assert.ok(await waiting.isHidden())
  assert.ok(await request.isEnabled())
  const writes = await page.evaluate(() => task.writes)
  assert.deepEqual(
    writes.map((w) => w.kind),
    ['proposal', 'proposal'],
  )
  assert.match(writes[0].text, /生成方案/)
  assert.match(writes[1].text, /修订方案/)
  for (const { text } of writes) {
    assert.match(text, /只讨论，不执行任务或修改文件。/)
    assert.doesNotMatch(text, /update_plan/)
  }
})

test('FE13.5 W19-356/358/778 a later snapshot without a report ID cannot restart a settled wait', async (t) => {
  const { page, sent, waiting, request } = await pending(t)
  await page.clock.install()
  await sent()
  await page.evaluate(
    (plan) => task.publish({ planReportId: 'accepted' }, { plan, planReportId: 'accepted' }),
    plan,
  )
  assert.ok(await request.isEnabled())
  assert.ok(await page.getByText(/阶段和进度未变/).isVisible())
  await page.evaluate(
    (plan) => task.publish({ planRevision: 'state', planReportId: null }, { plan, planReportId: null }),
    plan,
  )
  assert.ok(await request.isEnabled(), await page.locator('.plan-controls').innerText())
  assert.ok(await waiting.isHidden())
  const before = await page.evaluate(() => task.reads.length)
  await page.clock.fastForward(61000)
  assert.equal(await page.evaluate(() => task.reads.length), before)
  assert.equal(await page.evaluate(() => task.writes.length), 1)
})

test('FE13.5 W19-108/358 the previous issue cannot mask the timeout of a new request', async (t) => {
  const { page, sent, request } = await pending(t)
  await page.clock.install()
  const old = { planReportId: 'old-issue', plan, planIssue: '阶段 3 的状态无效。' }
  await page.evaluate((old) => task.publish({ planReportId: old.planReportId }, old), old)
  await page.getByText('计划未更新。' + old.planIssue, { exact: true }).waitFor()
  await sent()
  const before = await page.evaluate(() => task.reads.length)
  await page.clock.fastForward(61000)
  assert.equal(await page.evaluate(() => task.reads.length), before + 1)
  await page.evaluate(({ old, before }) => task.resolve(before, old), { old, before })
  assert.ok(await request.isEnabled())
  const timeout = page.getByText(/已等待 60 秒/)
  assert.ok(await timeout.isVisible(), await page.locator('.plan-controls').innerText())
  await page.evaluate(
    (old) => task.publish({ planReportId: 'new-issue' }, { ...old, planReportId: 'new-issue' }),
    old,
  )
  assert.ok(await page.getByText('计划未更新。' + old.planIssue, { exact: true }).isVisible())
  assert.ok(await timeout.isHidden())
  assert.equal(await page.evaluate(() => task.writes.length), 1)
})
