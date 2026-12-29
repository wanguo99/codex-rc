// Synthetic requests only. Confirm that every answer stays on its own native
// key and version and uses one value for each original question.
import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

const button = (row, name) => row.getByRole('button', { name, exact: true })
const field = (row) => row.locator('.question input')
const activate = (item, key) => (key === 'click' ? item.click() : item.press(key))
const choices = [{ label: '蓝' }, { label: '绿' }]
const questions = (options) => [{ id: 'colour', header: '选择', question: '选择颜色', options }]
const modifiers = ['Shift', 'Control', 'Alt', 'Meta']
const actions = ['click', 'Enter', 'Space']
const entered = '  合成答案  '
const focus = (item) => item.evaluate((el) => el === document.activeElement)
function exercise(label, inline, run) {
  test(label, () =>
    withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        page.setDefaultTimeout(9000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        if (inline) await ctx.sessionRow('项目 A').click()
        const panel = page.locator(inline ? '.inline-interaction' : '.interaction-window-stack')
        async function open(number, values, blocking = true) {
          const request = {
            key: 'question-' + number,
            contextVersion: number.toString(16).padStart(64, '0'),
            method: blocking ? 'item/tool/requestUserInput' : 'agentMessage/asyncQuestion',
            title: '合成提问 ' + number,
            blocking,
            submitted: false,
            questions: values,
            options: [],
          }
          ctx.controls.windowFixtures = { east: [request], west: [] }
          Object.assign(ctx.a, {
            needsAttention: true,
            blockingAttention: blocking,
            pendingKeys: [request.key],
            pendingCount: 1,
          })
          ctx.versions.east.revision++
          ctx.publish()
          if (!inline) await panel.locator('.interaction-banner-main').click()
          const row = panel.locator('.request-card').first()
          await row.waitFor()
          const count = ctx.windowWrites.length
          async function send(item, key, answers) {
            assert.equal(ctx.windowWrites.length, count)
            const [response] = await Promise.all([
              page.waitForResponse(
                '**/targets/east/threads/shared/interactions/' + request.key + '/responses',
              ),
              activate(item, key),
            ])
            assert.equal(response.request().method(), 'POST')
            assert.equal(response.status(), 200)
            await row.waitFor({ state: 'detached' })
            assert.equal(ctx.windowWrites.length, count + 1)
            const written = ctx.windowWrites.at(-1)
            assert.equal(written.target, 'east')
            assert.equal(written.key, request.key)
            assert.equal(written.body.contextVersion, request.contextVersion)
            assert.equal(written.body.connectionEpoch, ctx.versions.east.epoch)
            assert.deepEqual(written.body.answers, answers)
            assert.deepEqual(Object.keys(written.body).sort(), [
              'answers',
              'connectionEpoch',
              'contextVersion',
              'operationId',
            ])
          }
          return { row, request, send, count }
        }
        await run(open, panel, ctx)
        assert.deepEqual(ctx.commandWrites, [])
        assert.deepEqual(ctx.interactionWrites, [])
        assert.equal(
          new Set(ctx.windowWrites.map(({ body }) => body.operationId)).size,
          ctx.windowWrites.length,
        )
      },
      { personal: { revision: 1, settings: { autoInteractionPopup: !inline } } },
    ),
  )
}
for (const inline of [false, true]) {
  for (const blocking of [true, false]) {
    const start = 356 + (inline ? 14 : 0) + (blocking ? 0 : 7)
    exercise(
      'W18-' + start + '–' + (start + 6) + ' single question choice and text',
      inline,
      async (open, _panel, { windowWrites }) => {
        for (const [i, key] of actions.entries()) {
          const { row, send } = await open(start + i, questions(choices), blocking)
          assert.equal(await field(row).count(), 0)
          assert.equal(await row.locator('.option').count(), 2)
          assert.equal(await row.getByText(/异步提问 · Codex 可以继续工作/).count(), Number(!blocking))
          // An off-screen candidate must only be revealed by its first
          // confirmation. These cases exercise an already visible choice.
          const option = button(row, '绿')
          await option.evaluate((el) => el.scrollIntoView({ block: 'center' }))
          assert.equal(await fullyVisible(option), true)
          await send(option, key, { colour: ['绿'] })
        }
        for (const [i, key] of ['Enter', ...actions].entries()) {
          const { row, send } = await open(start + 3 + i, questions(), blocking)
          const input = field(row)
          assert.equal(await input.getAttribute('maxlength'), '8000')
          assert.equal(await button(row, '提交答案').isEnabled(), false)
          await input.fill(entered)
          await send(i === 0 ? input : button(row, '提交答案'), key, { colour: [entered] })
        }
        assert.equal(windowWrites.length, 7)
      },
    )
  }
  const textStart = inline ? 910 : 878
  exercise(
    'W18-' + textStart + '–' + (textStart + 7) + ' composing, blank text and modified Enter',
    inline,
    async (open, _panel, { windowWrites }) => {
      for (const [i, key] of modifiers.entries()) {
        const { row, send, count } = await open(textStart + i, questions())
        const input = field(row)
        await input.fill('   ')
        const stopped = await input.evaluate((el, modifier) => {
          const parent = el.parentElement
          let bubbled = false
          const note = () => {
            bubbled = true
          }
          parent.addEventListener('keydown', note)
          const event = new KeyboardEvent('keydown', {
            key: 'Enter',
            cancelable: true,
            bubbles: true,
            [modifier]: true,
          })
          el.dispatchEvent(event)
          parent.removeEventListener('keydown', note)
          return [event.defaultPrevented, bubbled]
        }, ['shiftKey', 'ctrlKey', 'altKey', 'metaKey'][i])
        assert.deepEqual(stopped, [true, false])
        await input.press(key + '+Enter')
        assert.equal(await button(row, '提交答案').isEnabled(), false)
        await input.fill(entered)
        await input.dispatchEvent('compositionstart')
        await input.press('Enter')
        await input.dispatchEvent('compositionend')
        for (const flags of [{ repeat: true }, { keyCode: 229 }, { isComposing: true }])
          await input.dispatchEvent('keydown', { key: 'Enter', ...flags })
        assert.equal(windowWrites.length, count)
        assert.equal(await input.inputValue(), entered)
        await send(input, key + '+Enter', { colour: [entered] })
      }
      assert.equal(windowWrites.length, 4)
    },
  )
  const base = inline ? 926 : 894
  exercise(
    'W18-' + base + '–' + (base + 15) + ' modified navigation and confirmation',
    inline,
    async (open, _panel, { windowWrites }) => {
      for (const [i, key] of modifiers.entries()) {
        const { row, send, count } = await open(base + i, questions(choices))
        const list = row.locator('.option-list')
        assert.equal(await list.locator('.option.chosen').count(), 0)
        await list.press(key + '+ArrowDown')
        assert.ok(await focus(button(row, '蓝')))
        await button(row, '蓝').press(key + '+ArrowUp')
        assert.ok(await focus(button(row, '绿')))
        assert.equal(windowWrites.length, count)
        await send(list, key + '+Enter', { colour: ['绿'] })
        const other = await open(base + 12 + i, questions(choices))
        const target = button(other.row, '蓝')
        await target.focus()
        assert.ok(await focus(target))
        await other.send(target, key + '+Space', { colour: ['蓝'] })
      }
      assert.equal(windowWrites.length, 8)
    },
  )
}

for (const inline of [false, true]) {
  const start = inline ? 410 : 393
  exercise(
    'W18-' + start + '–' + (start + 16) + ' two questions share one final response',
    inline,
    async (open, panel, ctx) => {
      const first = panel.locator('.request-card').filter({ hasText: '颜色选择' })
      const last = panel.locator('.request-card').filter({ hasText: '补充说明' })
      const show = async (row) => {
        if (!inline) await panel.locator('.interaction-banner-main').click()
        await row.waitFor()
      }
      const items = [
        { id: 'colour', question: '颜色选择', header: '颜色', options: choices, isOther: true },
        { id: 'note', question: '补充说明', header: '说明' },
      ]
      for (const [i, key] of [...actions, 'custom'].entries()) {
        const { request, send, count } = await open(start + i, items)
        await first.waitFor()
        assert.match(await first.innerText(), /1\/2/)
        assert.equal(await button(first, '确认本题').isEnabled(), false)
        if (key === 'custom') {
          await field(first).fill('自填原文')
          await field(first).press('Enter')
        } else {
          await field(first).fill('旧文本')
          request.contextVersion = (start + 40 + i).toString(16).padStart(64, '0')
          ctx.versions.east.revision++
          ctx.publish()
          const restore = button(first, '找回之前的答案')
          await restore.waitFor()
          assert.equal(await field(first).inputValue(), '')
          await activate(restore, key)
          assert.equal(await field(first).inputValue(), '旧文本')
          assert.equal(ctx.windowWrites.length, count)
          await activate(button(first, '绿'), key)
          assert.equal(await field(first).inputValue(), '绿')
          assert.equal(await first.locator('.option.chosen .option-indicator').innerText(), '✓')
          assert.equal(ctx.windowWrites.length, count)
          await activate(button(first, '确认本题'), key)
        }
        await first.waitFor({ state: 'detached' })
        await show(last)
        assert.match(await last.innerText(), /已确认 1\/2/)
        assert.equal(await button(last, '提交全部答案').isEnabled(), false)
        assert.equal(ctx.windowWrites.length, count)
        if (key !== 'custom') {
          await activate(button(last, '修改已确认答案'), key)
          assert.match(await last.innerText(), /已确认 0\/2/)
          if (!inline) await panel.locator('.interaction-stack-preview').first().click()
          await show(first)
          assert.equal(await field(first).inputValue(), '绿')
          await activate(button(first, '确认本题'), key)
          await first.waitFor({ state: 'detached' })
          await show(last)
        }
        await field(last).fill(entered)
        const expected = { colour: [key === 'custom' ? '自填原文' : '绿'], note: [entered] }
        if (key === 'custom') await send(field(last), 'Enter', expected)
        else await send(button(last, '提交全部答案'), key, expected)
      }
      assert.equal(ctx.windowWrites.length, 4)
    },
  )
}

for (const inline of [false, true]) {
  exercise(
    'W18-344–350 replaced secret input in ' + (inline ? 'inline' : 'dock'),
    inline,
    async (open, _panel, ctx) => {
      const { row, request, send } = await open(345, [
        { ...questions(choices)[0], isSecret: true, isOther: true },
      ])
      const input = field(row)
      assert.equal(await input.getAttribute('type'), 'password')
      await input.fill('蓝')
      assert.equal(await button(row, '蓝').getAttribute('aria-pressed'), 'true')
      await input.fill('临时合成文本')
      assert.equal(await button(row, '蓝').getAttribute('aria-pressed'), 'false')
      request.contextVersion = 'b'.repeat(64)
      const received = ctx.page.waitForResponse('**/targets/east/threads/shared/interactions')
      ctx.versions.east.revision++
      ctx.publish()
      await received
      await ctx.page.waitForFunction(() =>
        [...document.querySelectorAll('.question input')].some((el) => el.value === ''),
      )
      assert.equal(await input.inputValue(), '')
      assert.equal(await button(row, '找回之前的答案').count(), 0)
      assert.equal(await button(row, '提交答案').isEnabled(), false)
      assert.deepEqual(ctx.windowWrites, [])
      await input.fill('x'.repeat(8001))
      assert.equal(await input.evaluate((el) => el.value.length), 8000)
      assert.equal(await button(row, '提交答案').isEnabled(), true)
      await input.fill('合成输入')
      await send(input, 'Enter', { colour: ['合成输入'] })
    },
  )
}

function fullyVisible(option) {
  return option.evaluate((el) => {
    const area = el.closest('.inline-interaction, .dialog-body')
    const frame = area.getBoundingClientRect()
    const item = el.getBoundingClientRect()
    return item.top >= frame.top - 1 && item.bottom <= frame.bottom + 1
  })
}

exercise('W18-338/339 reveal a hidden option before accepting it', true, async (open, _panel, ctx) => {
  const many = Array.from({ length: 15 }, (_, i) => ({ label: '预设' + i }))
  const { row, send } = await open(338, questions(many), false)
  for (const [label, top] of [
    ['预设14', 0],
    ['预设0', 1],
  ]) {
    const target = button(row, label)
    await target.focus()
    await target.evaluate((el, end) => {
      const frame = el.closest('.inline-interaction')
      frame.scrollTop = end ? frame.scrollHeight : 0
    }, top)
    assert.equal(await fullyVisible(target), false)
    await ctx.page.keyboard.press('Enter')
    assert.equal(await fullyVisible(target), true)
    assert.ok(await focus(target))
    assert.deepEqual(ctx.windowWrites, [])
  }
  await send(button(row, '预设0'), 'Enter', { colour: ['预设0'] })
})
