import { assert, button, component, field, test } from './harness.mjs'
import { gone, phone, swipe } from './workbench.mjs'
import { adjust, progress, sample } from './refresh-plan-progress.mjs'

const original = '待核对的目标'
const replace = (p) => button(p, '确认替换目标')
const start = async (p, body = '补充验收条件') => {
  await button(p, '重新制定目标').click()
  await field(p, '目标内容').fill(body)
}

test('已激活目标按实时空闲条件区分重拟和普通编辑，缺模式名和模式修订不等于 Plan', async (t) => {
  const p = await component(t)
  await progress(p, { thread: { collaborationMode: null, modeRevision: null } })
  const redraft = button(p, '重新制定目标')
  await redraft.waitFor()
  // CHECK fresh-goal-no-mode
  assert.ok(await redraft.isEnabled())
  for (const patch of [
    { canSend: false },
    { status: 'active' },
    { activeTurnId: 'new-turn' },
    { needsAttention: true },
    { pendingCount: 1 },
    { pendingUncertain: true },
    { flags: ['waiting'] },
    { collaborationMode: 'plan' },
  ]) {
    await progress(p, { thread: patch })
    await button(p, '编辑目标').waitFor()
    // CHECK fresh-goal-fallback
    assert.equal(await redraft.count(), 0)
  }
  for (const goal of [{ status: 'paused' }, { revision: null }]) {
    await progress(p, { goal })
    // CHECK fresh-goal-status
    assert.ok(await button(p, '编辑目标').isEnabled())
    assert.equal(await redraft.count(), 0)
  }
  for (const goal of [{ updatedAt: null }, { attachment: 'unavailable' }]) {
    await progress(p, { goal })
    await p.getByText('已激活', { exact: true }).waitFor()
    // CHECK fresh-goal-hidden
    assert.equal(await button(p, /编辑目标|重新制定目标/).count(), 0)
  }
  await progress(p, { empty: true, launch: 'unknown' })
  await button(p, '创建目标').click()
  await field(p, '目标内容').fill('保留启动回执')
  await button(p, '创建并开始').click()
  await p.getByText(/启动消息结果待核对/).waitFor()
  // CHECK fresh-goal-unknown-launch
  assert.equal(await redraft.count(), 0)
  assert.ok(await button(p, '编辑目标').isEnabled())
})

test('重拟展开与折叠原文，长原文允许独立滚动选择，空格与回车均不提交', async (t) => {
  const p = await component(t, phone)
  const text = '需保留的要求\n'.repeat(60).trim()
  await progress(p, { goal: { objective: text } })
  await button(p, '重新制定目标').click()
  const content = field(p, '目标内容')
  const restore = button(p, '还原原文')
  // CHECK fresh-goal-initial
  assert.deepEqual([await content.inputValue(), await content.getAttribute('rows')], [text, '6'])
  assert.ok(await restore.isDisabled())
  assert.ok(await replace(p).isDisabled())
  assert.equal(await button(p, '填入示例').count(), 0)
  assert.match(await p.locator('form').innerText(), /已带入原文，修改并确认后生效/)
  assert.match(await p.locator('form').innerText(), /替换后可能立即开工并消耗额度/)
  const disclosure = p.locator('.original-goal')
  const title = disclosure.locator('summary')
  const source = disclosure.locator('p')
  await content.fill('修改稿')
  for (const action of ['click', 'tap', 'Space', 'Enter']) {
    const toggle = () => (action === 'click' || action === 'tap' ? title[action]() : title.press(action))
    await toggle()
    await source.waitFor()
    // CHECK fresh-goal-show
    assert.equal(await source.textContent(), text)
    await toggle()
    await gone(source)
    // CHECK fresh-goal-hide
    assert.equal(await disclosure.evaluate((el) => el.open), false)
    assert.equal(await content.inputValue(), '修改稿')
  }
  await title.click()
  const selected = await source.evaluate((el) => {
    el.scrollTop = 80
    const range = new Range()
    range.selectNodeContents(el)
    const selection = getSelection()
    selection.removeAllRanges()
    selection.addRange(range)
    return [getComputedStyle(el).userSelect, el.scrollTop, selection.toString().trim()]
  })
  // CHECK fresh-goal-original
  assert.deepEqual(selected, ['text', 80, text])
  await restore.click()
  // CHECK fresh-goal-restore
  assert.equal(await content.inputValue(), text)
  assert.ok(await restore.isDisabled())
  assert.ok(await replace(p).isDisabled())
  await content.fill('修改稿')
  await content.press('End')
  await content.press('Enter')
  // CHECK fresh-goal-newline
  assert.equal(await content.inputValue(), '修改稿\n')
  await button(p, '取消').click()
  // CHECK fresh-goal-cancel
  assert.equal(await content.count(), 0)
  assert.deepEqual((await sample(p)).changes, [])
})

test('重拟去空白、限制附件长度并只提交一次带原版本的可核对修改', async (t) => {
  const p = await component(t)
  await progress(p)
  await start(p, '  ' + original + '\n')
  const content = field(p, '目标内容')
  // CHECK fresh-goal-trim
  assert.ok(await replace(p).isDisabled())
  assert.ok(await button(p, '还原原文').isEnabled())
  await content.fill('空'.repeat(30001))
  // CHECK fresh-goal-too-long
  assert.match(await p.getByRole('alert').innerText(), /目标附件上限为 30000 个字符/)
  assert.ok(await replace(p).isDisabled())
  const objective = '保'.repeat(4001)
  await content.fill(' ' + objective + ' ')
  await p.getByText(/保存到目标设备/).waitFor()
  await replace(p).click()
  await button(p, '重新制定目标').waitFor()
  const { reads, changes, controls } = await sample(p)
  // CHECK fresh-goal-long
  assert.deepEqual(changes, [
    {
      change: 'edit',
      replaceIfIdle: true,
      expectedUpdatedAt: 31,
      expectedRevision: 'b'.repeat(64),
      objective,
      useAttachment: true,
    },
  ])
  assert.deepEqual([reads, controls], [['goal', 'goal'], 1])
  await progress(p, { data: { attachmentSupported: false } })
  await start(p, objective)
  // CHECK fresh-goal-long-denied
  assert.match(await p.getByRole('alert').innerText(), /当前连接不支持保存目标附件/)
  assert.ok(await replace(p).isDisabled())
})

test('编辑中状态变化保留原先选择的编辑方式，失去空闲、目标变化或预检不符均不提交重拟', async (t) => {
  const p = await component(t)
  await progress(p, { thread: { status: 'active' } })
  await button(p, '编辑目标').click()
  await adjust(p, { status: 'idle' })
  const content = field(p, '目标内容')
  await content.fill('仍用普通编辑')
  await button(p, '确认编辑目标').click()
  await button(p, '重新制定目标').waitFor()
  // CHECK fresh-goal-edit-intent
  assert.deepEqual((await sample(p)).changes, [
    { change: 'edit', expectedUpdatedAt: 31, expectedRevision: 'b'.repeat(64), objective: '仍用普通编辑' },
  ])
  await progress(p)
  await start(p)
  await adjust(p, { pendingUncertain: true })
  await p.getByText(/会话状态已变化，草稿已保留/).waitFor()
  // CHECK fresh-goal-block-live
  assert.ok(await replace(p).isDisabled())
  assert.equal(await button(p, '确认编辑目标').count(), 0)
  await adjust(p, { pendingUncertain: false })
  // CHECK fresh-goal-recover
  assert.ok(await replace(p).isEnabled())
  await adjust(p, { activeTurnId: 'new', goalRevision: 3 })
  await p.getByText(/目标已变化，请保留需要的内容/).waitFor()
  // CHECK fresh-goal-stale
  assert.ok(await replace(p).isDisabled())
  assert.equal(await content.inputValue(), '补充验收条件')
  assert.equal((await sample(p)).controls, 0)
  for (const patch of [{ flags: ['blocked'] }, { collaborationMode: 'plan' }, { canSend: false }]) {
    await progress(p, { preflight: patch })
    await start(p)
    await replace(p).click()
    await p
      .getByRole('alert')
      .filter({ hasText: /未替换目标/ })
      .waitFor()
    const { changes, controls } = await sample(p)
    // CHECK fresh-goal-block-check
    assert.deepEqual([controls, changes, await content.inputValue()], [1, [], '补充验收条件'])
  }
})

test('发起重拟预检后原会话或目标变化时再次拦截，处理期间保护表单和侧滑返回', async (t) => {
  const p = await component(t, phone)
  for (const after of [{ needsAttention: true }, { goalRevision: 3 }]) {
    await progress(p)
    await start(p)
    await p.evaluate(() => (sample.gate = true))
    await replace(p).click()
    await p.waitForFunction(() => !!window.finishControl)
    // CHECK fresh-goal-busy
    assert.ok(await button(p, '还原原文').isDisabled())
    assert.ok(await replace(p).isDisabled())
    assert.ok(await field(p, '目标内容').isDisabled())
    await swipe(p.locator('.progress-body'), 60, 180, 0, 'hold')
    assert.equal(await p.locator('[data-swipe=task]').count(), 0)
    await adjust(p, after)
    await p.evaluate(() => {
      window.finishControl()
      delete window.finishControl
    })
    await p
      .getByRole('alert')
      .filter({ hasText: /未替换目标/ })
      .waitFor()
    // CHECK fresh-goal-block-after
    assert.deepEqual((await sample(p)).changes, [])
    assert.equal(await field(p, '目标内容').inputValue(), '补充验收条件')
  }
})

test('直接拒绝与核对回执后拒绝都保留原修改，重挂表单后重新核对确认文字', async (t) => {
  const p = await component(t, phone)
  for (const state of ['rejected', 'unknown']) {
    await progress(p, { state })
    await start(p)
    await replace(p).click()
    if (state === 'unknown') {
      const check = button(p, '核对结果')
      await check.waitFor()
      await swipe(p.locator('.progress-body'), 60, 180, 0, 'hold')
      // CHECK fresh-goal-review-swipe
      assert.equal(await p.locator('[data-swipe=task]').count(), 0)
      await p.evaluate(() => (sample.state = 'rejected'))
      await check.click()
    }
    await p
      .getByRole('alert')
      .filter({ hasText: /已保留草稿/ })
      .waitFor()
    const { changes, reviews } = await sample(p)
    // CHECK fresh-goal-rejected
    assert.equal(await field(p, '目标内容').inputValue(), '补充验收条件')
    assert.deepEqual([changes.length, changes[0].replaceIfIdle], [1, true])
    if (state === 'unknown') {
      // CHECK fresh-goal-review-rejected
      assert.deepEqual(reviews, ['demo'])
      assert.equal(await replace(p).count(), 0)
      assert.ok(await button(p, '确认编辑目标').isEnabled())
    } else {
      // CHECK fresh-goal-direct-rejected
      assert.ok(await replace(p).isEnabled())
      assert.deepEqual(reviews, [])
    }
  }
})
