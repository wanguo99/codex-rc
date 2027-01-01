// Synthetic API, plus a component harness to order the control, receipt and detail reads explicitly.
import assert from 'node:assert/strict'
import test from 'node:test'
import { panel } from '../../frontend/tests/tasks/panel.mjs'
import { button, prepare, draft } from '../../frontend/tests/tasks/review/workspace.mjs'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'

const previous = 'a'.repeat(64)
const current = 'b'.repeat(64)
const earlier = 'c'.repeat(64)
const later = 'd'.repeat(64)
const sending = '正在发送计划请求'
const waiting = '已发送，等待 Codex 上报阶段清单。'
const ended = '本轮已结束，未收到新的阶段清单。请检查计划工具设置。'
const received = '已收到本轮清单。'

test('W19-777 idle to idle after a confirmed ordinary message rechecks H088 exactly once', () =>
  withWorkspaceFixture(async (ctx) => {
    Object.assign(ctx.a, { status: 'idle', activeTurnId: null, lastAgentVersion: earlier })
    const control = (inputVersion, lastAgentVersion) => {
      ctx.controls.controlStatusOverride = { serialMessages: true, inputVersion, lastAgentVersion }
    }
    control(previous, earlier)
    const { page, toggle, ready, plan, path, scope, input, reads, writes } = await prepare(ctx)
    page.setDefaultTimeout(6000)
    const receipt = Promise.withResolvers()
    await page.route(path + 'messages', async (route) => {
      const { operationId } = route.request().postDataJSON()
      await receipt.promise
      await route.fulfill({
        json: {
          ...scope,
          operationId,
          action: 'message',
          state: 'confirmed',
          reviewed: false,
          updatedAt: 1,
          accepted: true,
        },
      })
    })
    await toggle.click()
    await ready.waitFor()
    const request = button(plan, '更新计划')
    const status = plan.locator('.plan-controls > [role=status]')
    async function check(response, version, reply) {
      const { inputVersion, thread, serialMessages, targetId, epoch } = await response.json()
      assert.deepEqual(
        [
          response.status(),
          targetId,
          epoch,
          thread.id,
          thread.collaborationMode,
          serialMessages,
          thread.attached,
          thread.canSend,
          thread.status,
          thread.activeTurnId,
          inputVersion,
          thread.lastAgentVersion,
        ],
        [
          200,
          scope.targetId,
          scope.epoch,
          scope.threadId,
          'default',
          true,
          true,
          true,
          'idle',
          null,
          version,
          reply,
        ],
      )
    }
    const once = [['POST', '/api/v2/targets/east/threads/shared/messages']]
    try {
      const [before, post] = await Promise.all([
        page.waitForResponse(path + 'control'),
        page.waitForRequest(path + 'messages'),
        request.click(),
      ])
      await check(before, previous, earlier)
      const body = post.postDataJSON()
      assert.deepEqual(
        [body.inputVersion, body.expectedTurnId, body.followCurrent],
        [previous, null, undefined],
      )
      assert.ok(body.operationId && body.text.includes('update_plan') && !body.text.includes(draft))
      assert.equal(await status.innerText(), sending)
      assert.deepEqual(reads, ['plan'])
      control(current, later)
      const [confirmed, after] = await Promise.all([
        page.waitForResponse(path + 'messages'),
        page.waitForResponse(path + 'control'),
        receipt.resolve(),
      ])
      const record = await confirmed.json()
      assert.deepEqual(
        [confirmed.status(), record.operationId, record.state],
        [200, body.operationId, 'confirmed'],
      )
      await check(after, current, later)
      await plan.locator('.plan-mode:enabled').waitFor()
      assert.equal(await status.innerText(), ended)
      await request.and(plan.locator('button:enabled')).waitFor()
      assert.ok(await status.isVisible())
      assert.ok(await request.isEnabled())
      assert.deepEqual(reads, ['plan', 'plan'])
      assert.deepEqual(writes, once)
      await button(plan, '关闭工作计划').click()
      assert.equal(await input.inputValue(), draft)
      assert.deepEqual(writes, once)
    } finally {
      receipt.resolve()
    }
  }))

// The component port can deliberately retain a stale button even when a new
// request would have been blocked by an unverified H086 in the workspace.
async function pending(t, initial = previous, reply = earlier) {
  const page = await panel(t)
  await page.clock.install()
  await page.evaluate(
    async ([input, reply]) => {
      const { props, reads, writes } = task
      Object.assign(props.thread, {
        activeTurnId: null,
        collaborationMode: 'default',
        lastAgentVersion: reply,
      })
      props.mode.idleInput = input
      props.mode.display = { ...props.thread }
      props.requestPlan = (scope, text, signal, kind) =>
        new Promise((done) => {
          writes.push(kind)
          task.finish = async (error = '') => {
            done(error)
            await Promise.resolve()
            await window.Vue.nextTick()
          }
        })
      task.verify = async (input, lastAgentVersion) => {
        props.mode.display = { ...props.thread, lastAgentVersion }
        props.mode.idleInput = input
        await window.Vue.nextTick()
      }
      await task.resolve(reads.length - 1, {})
    },
    [initial, reply],
  )
  await button(page, '生成计划').click()
  assert.deepEqual(await state(page), [sending, true, ['plan'], ['steps']])
  return page
}
function state(page) {
  return page.evaluate(() => [
    document.querySelector('.plan-controls > [role=status]')?.innerText ?? '',
    document.querySelector('button.plan-request').disabled,
    task.reads.map((read) => read.section),
    task.writes,
  ])
}
for (const [reason, initial, input, reply] of [
  ['missing original idle control', null, current, later],
  ['missing replacement idle control', previous, null, later],
  ['unchanged input', previous, previous, later],
  ['missing agent reply', previous, current, null],
  ['unchanged reply', previous, current, earlier],
]) {
  test('W19-777 no ordinary turn ending with ' + reason, async (t) => {
    const page = await pending(t, initial)
    await page.evaluate(
      async ([input, reply]) => {
        await task.finish()
        await task.verify(input, reply)
      },
      [input, reply],
    )
    assert.deepEqual(await state(page), [waiting, true, ['plan'], ['steps']])
  })
}

test('W19-777 new catalog reply without a verified idle control cannot end a turn', async (t) => {
  const page = await pending(t)
  await page.evaluate(async (reply) => {
    await task.finish()
    task.props.mode.display = undefined
    task.props.mode.idleInput = undefined
    await task.update({ lastAgentVersion: reply })
  }, later)
  assert.deepEqual(await state(page), [waiting, true, ['plan'], ['steps']])
})

test('W19-777 a failed message is still retryable after a fresh idle reply without a detail read', async (t) => {
  const page = await pending(t)
  await page.evaluate(async ([input, reply]) => task.verify(input, reply), [current, later])
  assert.deepEqual(await state(page), [sending, true, ['plan'], ['steps']])
  await page.evaluate(() => task.finish('合成发送失败'))
  assert.deepEqual(await state(page), ['合成发送失败', false, ['plan'], ['steps']])
  await page.clock.fastForward(61000)
  assert.deepEqual(await state(page), ['合成发送失败', false, ['plan'], ['steps']])
})

test('W19-777 an early H088 report wins over idle reply and late message receipt', async (t) => {
  const page = await pending(t)
  await page.evaluate(
    async ([input, reply]) => {
      const planReportId = '1'.repeat(32)
      await task.update({ planReportId })
      await task.resolve(1, {
        planReportId,
        plan: { turnId: 'done', steps: [{ step: '已上报', status: 'completed' }] },
      })
      await task.verify(input, reply)
    },
    [current, later],
  )
  assert.deepEqual(await state(page), [sending, true, ['plan', 'plan'], ['steps']])
  await page.evaluate(() => task.finish())
  assert.deepEqual(await state(page), [received, false, ['plan', 'plan'], ['steps']])
  await page.clock.fastForward(61000)
  assert.deepEqual(await state(page), [received, false, ['plan', 'plan'], ['steps']])
})

for (const before of [true, false]) {
  test(
    'W19-777 ordinary idle reply ' +
      (before ? 'before' : 'after') +
      ' H096 triggers exactly one recheck after confirmation',
    async (t) => {
      const page = await pending(t, previous, before ? earlier : null)
      if (before) {
        await page.evaluate(([input, reply]) => task.verify(input, reply), [current, later])
        await page.clock.fastForward(61000)
        assert.deepEqual(await state(page), [sending, true, ['plan'], ['steps']])
        await page.evaluate(() => task.finish())
      } else {
        await page.evaluate(() => task.finish())
        assert.deepEqual(await state(page), [waiting, true, ['plan'], ['steps']])
        await page.evaluate(([input, reply]) => task.verify(input, reply), [current, later])
      }
      assert.deepEqual(await state(page), [ended, true, ['plan', 'plan'], ['steps']])
      await page.evaluate(() => task.resolve(1, {}))
      assert.deepEqual(await state(page), [ended, false, ['plan', 'plan'], ['steps']])
      await page.evaluate(() => task.verify('e'.repeat(64), 'f'.repeat(64)))
      await page.clock.fastForward(61000)
      assert.deepEqual(await state(page), [ended, false, ['plan', 'plan'], ['steps']])
    },
  )
}

test('W19-777 an in-flight report read is not aborted by an idle reply and a delayed receipt', async (t) => {
  const page = await pending(t)
  const planReportId = '2'.repeat(32)
  await page.evaluate((planReportId) => task.update({ planReportId }), planReportId)
  assert.deepEqual(await state(page), [sending, true, ['plan', 'plan'], ['steps']])
  await page.evaluate(
    async ([input, reply]) => {
      await task.verify(input, reply)
      await task.finish()
    },
    [current, later],
  )
  assert.deepEqual(await state(page), [waiting, true, ['plan', 'plan'], ['steps']])
  assert.equal(await page.evaluate(() => task.reads[1].signal.aborted), false)
  await page.evaluate(
    (planReportId) =>
      task.resolve(1, {
        planReportId,
        plan: { turnId: 'done', steps: [{ step: '已上报', status: 'completed' }] },
      }),
    planReportId,
  )
  assert.deepEqual(await state(page), [received, false, ['plan', 'plan'], ['steps']])
  await page.clock.fastForward(61000)
  assert.deepEqual(await state(page), [received, false, ['plan', 'plan'], ['steps']])
})

test('W19-777 leaving an active turn waits for its already running H088 report read', async (t) => {
  const page = await pending(t)
  const planReportId = '3'.repeat(32)
  await page.evaluate(async (planReportId) => {
    await task.finish()
    const active = { status: 'active', activeTurnId: 'observed' }
    task.props.mode.idleInput = undefined
    task.props.mode.display = { ...task.props.thread, ...active }
    await task.update(active)
    await task.update({ planReportId })
  }, planReportId)
  assert.deepEqual(await state(page), [waiting, true, ['plan', 'plan'], ['steps']])
  await page.evaluate(
    async ([input, reply]) => {
      const idle = { status: 'idle', activeTurnId: null, lastAgentVersion: reply }
      task.props.mode.display = { ...task.props.thread, ...idle }
      task.props.mode.idleInput = input
      await task.update(idle)
    },
    [current, later],
  )
  assert.deepEqual(await state(page), [waiting, true, ['plan', 'plan'], ['steps']])
  assert.equal(await page.evaluate(() => task.reads[1].signal.aborted), false)
  await page.evaluate(
    (planReportId) =>
      task.resolve(1, {
        planReportId,
        plan: { turnId: 'observed', steps: [{ step: '本轮已上报', status: 'completed' }] },
      }),
    planReportId,
  )
  assert.deepEqual(await state(page), [received, false, ['plan', 'plan'], ['steps']])
  await page.clock.fastForward(61000)
  assert.deepEqual(await state(page), [received, false, ['plan', 'plan'], ['steps']])
})

// Isolate the observer from the workspace store, which normally suspends
// fresh control reads during submission. The receipt still owns success.
for (const failure of [true, false]) {
  test(
    'W19-777 a short active turn before H096 ' +
      (failure ? 'rejection never rereads' : 'confirmation rereads once'),
    async (t) => {
      const page = await pending(t)
      await page.evaluate(
        async ([input, reply]) => {
          const active = { status: 'active', activeTurnId: 'early' }
          task.props.mode.idleInput = undefined
          task.props.mode.display = { ...task.props.thread, ...active }
          await task.update(active)
          const idle = { status: 'idle', activeTurnId: null, lastAgentVersion: reply }
          task.props.mode.display = { ...task.props.thread, ...idle }
          task.props.mode.idleInput = input
          await task.update(idle)
        },
        [current, later],
      )
      assert.deepEqual(await state(page), [sending, true, ['plan'], ['steps']])
      await page.clock.fastForward(61000)
      assert.deepEqual(await state(page), [sending, true, ['plan'], ['steps']])
      await page.evaluate((error) => task.finish(error), failure ? '合成发送失败' : '')
      if (failure) {
        assert.deepEqual(await state(page), ['合成发送失败', false, ['plan'], ['steps']])
      } else {
        assert.deepEqual(await state(page), [ended, true, ['plan', 'plan'], ['steps']])
        await page.evaluate(() => task.resolve(1, {}))
        assert.deepEqual(await state(page), [ended, false, ['plan', 'plan'], ['steps']])
      }
      await page.clock.fastForward(61000)
      assert.deepEqual(await state(page), [
        failure ? '合成发送失败' : ended,
        false,
        failure ? ['plan'] : ['plan', 'plan'],
        ['steps'],
      ])
    },
  )
}

// Freeze before the synthetic receipt so the 60 s deadline has a fixed origin.
async function confirmed(t) {
  const page = await pending(t)
  await page.clock.pauseAt(new Date((await page.evaluate(() => Date.now())) + 10000))
  await page.evaluate(() => task.finish())
  assert.deepEqual(await state(page), [waiting, true, ['plan'], ['steps']])
  return page
}
const expired = '已等待 60 秒，尚未收到新清单。可刷新核对或检查计划工具设置。'
for (const report of [true, false]) {
  test(
    'W19-358/777 the deadline preserves ' + (report ? 'a pending H088 report' : 'a manual refresh'),
    async (t) => {
      const page = await confirmed(t)
      await page.clock.fastForward(59999)
      assert.deepEqual(await state(page), [waiting, true, ['plan'], ['steps']])
      const planReportId = '4'.repeat(32)
      if (report) {
        await page.evaluate((id) => task.update({ planReportId: id }), planReportId)
      } else {
        const refresh = button(page, '刷新')
        assert.ok(await refresh.isEnabled())
        await refresh.evaluate((el) => el.click())
      }
      assert.deepEqual(await state(page), [waiting, true, ['plan', 'plan'], ['steps']])
      await page.clock.fastForward(1)
      assert.deepEqual(await state(page), [expired, true, ['plan', 'plan'], ['steps']])
      assert.equal(await page.evaluate(() => task.reads[1].signal.aborted), false)
      await page.evaluate(
        ([report, planReportId]) =>
          task.resolve(
            1,
            report
              ? {
                  planReportId,
                  plan: { turnId: 'done', steps: [{ step: '及时上报', status: 'completed' }] },
                }
              : {},
          ),
        [report, planReportId],
      )
      assert.deepEqual(await state(page), [report ? received : expired, false, ['plan', 'plan'], ['steps']])
      await page.clock.fastForward(61000)
      assert.deepEqual(await state(page), [report ? received : expired, false, ['plan', 'plan'], ['steps']])
    },
  )
}

for (const observed of [true, false]) {
  test(
    'W19-358/777 one timeout read when ' +
      (observed ? 'an active' : 'an unseen') +
      ' turn ends during readback',
    async (t) => {
      const page = await confirmed(t)
      if (observed)
        await page.evaluate(async () => {
          const active = { status: 'active', activeTurnId: 'first' }
          task.props.mode.idleInput = undefined
          task.props.mode.display = { ...task.props.thread, ...active }
          await task.update(active)
        })
      await page.clock.fastForward(59999)
      assert.deepEqual(await state(page), [waiting, true, ['plan'], ['steps']])
      await page.clock.fastForward(1)
      assert.deepEqual(await state(page), [expired, true, ['plan', 'plan'], ['steps']])
      await page.evaluate(
        async ([input, reply]) => {
          const idle = { status: 'idle', activeTurnId: null, lastAgentVersion: reply }
          task.props.mode.display = { ...task.props.thread, ...idle }
          task.props.mode.idleInput = input
          await task.update(idle)
          await task.resolve(1, {})
        },
        [current, later],
      )
      assert.deepEqual(await state(page), [expired, false, ['plan', 'plan'], ['steps']])
      await page.clock.fastForward(61000)
      assert.deepEqual(await state(page), [expired, false, ['plan', 'plan'], ['steps']])
    },
  )
}

test('W19-358 a second request owns a fresh 60 seconds', async (t) => {
  const page = await confirmed(t)
  await page.clock.fastForward(59000)
  await page.evaluate(async () => {
    const planReportId = '5'.repeat(32)
    await task.update({ planReportId })
    await task.resolve(1, {
      planReportId,
      plan: { turnId: 'done', steps: [{ step: '第一轮', status: 'completed' }] },
    })
  })
  assert.deepEqual(await state(page), [received, false, ['plan', 'plan'], ['steps']])
  await button(page, '更新计划').evaluate((el) => el.click())
  await page.evaluate(() => task.finish())
  await page.clock.fastForward(1000)
  assert.deepEqual(await state(page), [waiting, true, ['plan', 'plan'], ['steps', 'steps']])
  await page.clock.fastForward(58999)
  assert.deepEqual(await state(page), [waiting, true, ['plan', 'plan'], ['steps', 'steps']])
  await page.clock.fastForward(1)
  assert.deepEqual(await state(page), [expired, true, ['plan', 'plan', 'plan'], ['steps', 'steps']])
  await page.evaluate(() => task.resolve(2, {}))
  assert.deepEqual(await state(page), [expired, false, ['plan', 'plan', 'plan'], ['steps', 'steps']])
})

for (const unmount of [true, false]) {
  test('W19-358 retire the timer on ' + (unmount ? 'unmount' : 'mode change'), async (t) => {
    const page = await confirmed(t)
    await page.clock.fastForward(59999)
    await page.evaluate(async (unmount) => {
      if (unmount) return task.app.unmount()
      const plan = { collaborationMode: 'plan' }
      task.props.mode.display = { ...task.props.thread, ...plan }
      await task.update(plan)
    }, unmount)
    await page.clock.fastForward(61000)
    assert.deepEqual(await page.evaluate(() => [task.reads.map((r) => r.section), task.writes]), [
      ['plan'],
      ['steps'],
    ])
    if (!unmount) assert.deepEqual(await state(page), ['', false, ['plan'], ['steps']])
  })
}
