import { active, assert, button, component, emitted, mount, patch, test } from './harness.mjs'
import { tick } from './workbench.mjs'

const base = {
  key: 'one',
  method: 'item/tool/requestUserInput',
  title: '模拟问题',
  options: [],
  submitted: false,
  contextVersion: 'a'.repeat(64),
}
const option = {
  id: 'only',
  header: '选项',
  question: '选择一项',
  isOther: false,
  options: [
    { label: '甲', description: '第一个' },
    { label: '乙', description: '第二个' },
  ],
}
const prompt = {
  id: 'free',
  header: '说明',
  question: '补充内容',
  isOther: true,
  options: [{ label: '默认' }],
}
const request = (q, async = false) => ({
  ...base,
  questions: [q],
  ...(async ? { method: 'agentMessage/asyncQuestion', blocking: false, dismissVersion: 'b'.repeat(64) } : {}),
})
const field = (p) => p.getByPlaceholder('输入其他操作或答案')
const card = (item, props = {}) => ({ request: item, disabled: false, sourceEnvironment: '示例', ...props })
const mountCard = (p, q, props = {}, async = false) =>
  mount(p, 'PendingCard.vue', card(request(q, async), props), ['answer'])
async function screen(t, inline = false) {
  const p = await component(t)
  await p.evaluate((inline) => {
    const app = document.getElementById('app')
    app.className = inline ? 'inline-interaction-body' : 'dialog-body'
    if (inline) app.parentElement.className = 'inline-interaction'
    app.style.cssText = 'position:relative;display:block;width:640px;height:520px;overflow:auto;'
  }, inline)
  return p
}

for (const inline of [false, true]) {
  test('roving context and keyboard confirmation in ' + (inline ? 'inline' : 'dock'), async (t) => {
    const p = await screen(t, inline)
    const options = p.locator('.option-list')
    const first = p.locator('.option').first()
    const last = p.locator('.option').last()
    await mountCard(p, option)
    assert.equal(await field(p).count(), 0)
    assert.match(await p.locator('.question').innerText(), /仅支持所列选项/)
    assert.equal(await button(p, '提交答案').count(), 0)
    await options.focus()
    await options.press('Enter')
    await options.press('Space')
    assert.deepEqual(await emitted(p), [])
    await options.press('ArrowUp')
    // CHECK decisions-up-down
    await active(last)
    assert.equal(await last.getAttribute('aria-pressed'), 'true')
    await last.press('ArrowDown')
    await active(first)
    await first.press('ArrowUp')
    await active(last)
    await last.press('ArrowUp')
    await active(first)
    assert.match(await first.innerText(), /第一个/)
    assert.match(await first.innerText(), /↵/)
    assert.deepEqual(await emitted(p), [])
    await first.press('Enter')
    assert.deepEqual(await emitted(p), [['answer', { answers: { only: ['甲'] } }]])
    await mountCard(p, option)
    await options.press('ArrowDown')
    await active(first)
    await first.press('Tab')
    // CHECK decisions-option-tab
    await active(last)
    await last.press('Shift+Tab')
    await active(first)
    await first.press('Space')
    assert.deepEqual(await emitted(p), [['answer', { answers: { only: ['甲'] } }]])
    await mountCard(p, option)
    await first.focus()
    const ignored = await first.evaluate((el) =>
      ['Enter', ' '].flatMap((key) =>
        [{ isComposing: true }, { keyCode: 229 }, { repeat: true }].map((flags) => {
          const e = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...flags })
          el.dispatchEvent(e)
          return e.defaultPrevented
        }),
      ),
    )
    // CHECK decisions-option-guard
    assert.deepEqual(ignored, Array(6).fill(true))
    assert.deepEqual(await emitted(p), [])
    await patch(p, { disabled: true })
    assert.equal(await options.getAttribute('tabindex'), '-1')
    assert.ok(await first.isDisabled())
    await mount(
      p,
      'PendingCard.vue',
      card({ ...base, method: 'item/commandExecution/requestApproval', options: ['accept', 'decline'] }),
      ['answer'],
    )
    await options.press('Enter')
    // CHECK decisions-group-enter
    assert.deepEqual(await emitted(p), [['answer', { choice: 'accept' }]])
  })

  test(
    'reveal clipped choice on first confirmation, confirm on the next ' + (inline ? 'inline' : 'dock'),
    async (t) => {
      const p = await screen(t, inline)
      const long = {
        ...option,
        options: Array.from({ length: 22 }, (_, i) => ({ label: '候选' + i, description: '长候选的说明' })),
      }
      await mountCard(p, long)
      const target = p.locator('.option').last()
      await target.focus()
      await tick(p)
      await p.evaluate(() => (document.getElementById('app').scrollTop = 0))
      await p.keyboard.press('Enter')
      // CHECK decisions-reveal
      assert.ok(await p.evaluate(() => document.getElementById('app').scrollTop > 0))
      assert.deepEqual(await emitted(p), [])
      await p.keyboard.press('Enter')
      assert.deepEqual(await emitted(p), [['answer', { answers: { only: ['候选21'] } }]])
      await mountCard(p, long)
      const first = p.locator('.option').first()
      await first.focus()
      await tick(p)
      await p.evaluate(() => (document.getElementById('app').scrollTop = 10000))
      await p.keyboard.press('Space')
      assert.deepEqual(await emitted(p), [])
      await p.keyboard.press('Space')
      assert.deepEqual(await emitted(p), [['answer', { answers: { only: ['候选0'] } }]])
    },
  )

  test(
    'single-question shortcuts, native-label option and custom input ' + (inline ? 'inline' : 'dock'),
    async (t) => {
      const p = await screen(t, inline)
      for (const async of [false, true]) {
        for (const how of ['click', 'Enter', 'Space']) {
          await mountCard(p, prompt, {}, async)
          const answer = p.locator('.option')
          if (how === 'click') await answer.click()
          else await answer.press(how)
          // CHECK decisions-select
          assert.deepEqual(await emitted(p), [['answer', { answers: { free: ['默认'] } }]])
        }
        for (const how of ['click', 'Enter', 'buttonEnter', 'buttonSpace']) {
          await mountCard(p, prompt, {}, async)
          const input = field(p)
          const submit = button(p, '提交答案')
          assert.ok(await submit.isDisabled())
          await input.fill('默认')
          assert.equal(await p.locator('.option.chosen').count(), 1)
          await input.fill('  说明  ')
          assert.equal(await p.locator('.option.chosen').count(), 0)
          assert.deepEqual(await emitted(p), [])
          if (how === 'click') await submit.click()
          else if (how === 'Enter') await input.press('Enter')
          else await submit.press(how.slice(6))
          // CHECK decisions-input
          assert.deepEqual(await emitted(p), [['answer', { answers: { free: ['  说明  '] } }]])
        }
      }
    },
  )
}

test('custom text composition, 229, repeated keys, invalid whitespace and the 8000 code-unit boundary', async (t) => {
  const p = await screen(t)
  await mountCard(p, { ...prompt, isSecret: true })
  const input = field(p),
    submit = button(p, '提交答案')
  // CHECK decisions-private
  assert.equal(await input.getAttribute('type'), 'password')
  assert.equal(await input.getAttribute('autocomplete'), 'off')
  assert.equal(await input.getAttribute('maxlength'), '8000')
  await input.fill('  \u3000 ')
  assert.ok(await submit.isDisabled())
  await input.press('Enter')
  await input.fill('示例候选')
  await input.dispatchEvent('compositionstart')
  await input.press('Enter')
  await input.dispatchEvent('compositionend')
  await input.evaluate((el) => {
    for (const flags of [{ isComposing: true }, { keyCode: 229 }, { repeat: true }]) {
      el.dispatchEvent(
        new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true, ...flags }),
      )
    }
  })
  // CHECK decisions-ime
  assert.deepEqual(await emitted(p), [])
  await input.fill('星'.repeat(8001))
  assert.equal((await input.inputValue()).length, 8000)
  await input.fill('🌙'.repeat(5000))
  assert.equal(Array.from(await input.inputValue()).length, 4000)
  await input.press('Enter')
  assert.equal((await emitted(p))[0][1].answers.free[0].length, 8000)
})

test('a changed option list removes an invalid answer and candidate, and local collapse hides the body only', async (t) => {
  const p = await screen(t)
  const draft = { values: { only: '乙' }, candidates: { only: '乙' } }
  const requestData = request(option)
  await mount(p, 'PendingCard.vue', card(requestData, { total: 2, draft }), ['answer'])
  const collapse = button(p, '折叠请求')
  await collapse.press('Enter')
  assert.equal(await p.locator('.request-content').isVisible(), false)
  await button(p, '展开请求').press('Space')
  assert.ok(await p.locator('.request-content').isVisible())
  assert.equal(await p.locator('.option.chosen').count(), 1)
  await patch(p, { request: request({ ...option, options: [option.options[0]] }) })
  // CHECK decisions-reset-option
  assert.deepEqual(await p.evaluate(() => window.props.draft), { values: {}, candidates: { only: '' } })
  assert.equal(await p.locator('.option.chosen').count(), 0)
  await collapse.click()
  await patch(p, { total: 1 })
  // CHECK decisions-collapse-card
  assert.equal(await button(p, '展开请求').getAttribute('aria-expanded'), 'false')
  await button(p, '展开请求').click()
  assert.equal(await collapse.count(), 0)
  assert.deepEqual(await emitted(p), [])
})

test('only explicit confirmation advances a blocking batch, editing clears confirmations and final payload preserves all IDs', async (t) => {
  const p = await screen(t)
  const draft = { values: {}, candidates: {} }
  const batch = [option, prompt]
  await mountCard(p, option, { draft, batch })
  await p.evaluate(() => {
    window.props.draft.dismissed = new Set(['free'])
  })
  await p.locator('.option').first().press('Space')
  assert.match(await p.locator('.option.chosen .option-indicator').innerText(), /✓/)
  assert.deepEqual(await emitted(p), [])
  await button(p, '确认本题').click()
  // CHECK decisions-restore-batch
  assert.deepEqual(
    await p.evaluate(() => [[...window.props.draft.confirmed], [...window.props.draft.dismissed]]),
    [['only'], []],
  )
  assert.deepEqual(await emitted(p), [])
  await patch(p, { request: request(prompt) })
  await button(p, '修改已确认答案').press('Enter')
  assert.equal(await p.evaluate(() => window.props.draft.confirmed.size), 0)
  await field(p).fill('另一题')
  await field(p).press('Enter')
  await patch(p, { request: request(option) })
  assert.equal(await field(p).count(), 0)
  assert.deepEqual(await emitted(p), [])
  await button(p, '提交全部答案').press('Enter')
  // CHECK decisions-batch
  assert.deepEqual(await emitted(p), [['answer', { answers: { only: ['甲'], free: ['另一题'] } }]])
})

test('deferred choice requires explicit action while an unavailable non-deferred answer is disabled', async (t) => {
  const p = await screen(t)
  const pending = { ...request(prompt, true), responseDisabled: true }
  await mount(p, 'PendingCard.vue', card(pending), ['answer'])
  assert.ok(await field(p).isDisabled())
  assert.match(await p.locator('.request-card').innerText(), /暂不接受答案/)
  await patch(p, { deferAnswer: true })
  assert.match(await p.locator('.request-card').innerText(), /排队后/)
  await p.locator('.option').press('Enter')
  assert.deepEqual(await emitted(p), [])
  await button(p, '排队提交').click()
  // CHECK decisions-queue-input
  assert.deepEqual(await emitted(p), [['answer', { answers: { free: ['默认'] } }]])
  await field(p).fill('排队答案')
  await field(p).press('Enter')
  assert.equal((await emitted(p))[1][1].answers.free[0], '排队答案')
})
