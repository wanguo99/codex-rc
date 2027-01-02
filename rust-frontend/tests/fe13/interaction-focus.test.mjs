import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'
import { presentQuestions } from '../workspace/question-cards.mjs'

const button = (panel, name) => panel.getByRole('button', { name, exact: true })
const focused = (item) => item.evaluate((el) => document.activeElement === el)
const frame = (page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))

// Model a platform IME on native browser key events. Keep the browser's
// default button activation so a missed guard would issue a real fixture POST.
async function guarded(page, control, key, overrides) {
  await control.focus()
  await page.evaluate((overrides) => {
    window.guard = { clicks: 0 }
    window.addEventListener(
      'keydown',
      (event) => {
        for (const [name, value] of Object.entries(overrides)) Object.defineProperty(event, name, { value })
        window.guardKey = event
      },
      { capture: true, once: true },
    )
    document.activeElement.addEventListener(
      'click',
      () => {
        window.guard.clicks++
      },
      { once: true },
    )
  }, overrides)
  await page.keyboard.press(key)
  await frame(page)
  return page.evaluate(() => ({ ...window.guard, blocked: window.guardKey.defaultPrevented }))
}

const ime = { keyCode: 229, isComposing: false }
for (const [name, key, flags] of [
  ['同意本次', 'Enter', ime],
  ['同意本次', 'Space', { isComposing: true }],
  ['同意本次', 'Enter', { repeat: true }],
  ['拒绝', 'Enter', { repeat: true }],
  ['关闭异步提问', 'Enter', { repeat: true }],
  ['关闭异步提问', 'Enter', ime],
]) {
  test(
    'FE13.7 W18-276/284/285/440/441 compact controls ignore ' +
      (flags.repeat ? 'repeat' : 'IME') +
      ' · ' +
      name +
      ' ' +
      key,
    () =>
      withWorkspaceFixture(async (ctx) => {
        const { page, interactionWrites, windowWrites } = ctx
        page.setDefaultTimeout(8000)
        const close = name === '关闭异步提问'
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        if (close)
          presentQuestions(
            ctx,
            [{ id: 'q', header: '合成', question: '暂缓回答', isOther: true }],
            false,
            true,
          )
        else {
          ctx.controls.windowFixtures = {
            east: [],
            west: [
              {
                key: 'pending',
                method: 'item/commandExecution/requestApproval',
                title: '待审批',
                options: ['accept', 'decline'],
                submitted: false,
                command: 'fixture',
              },
            ],
          }
          ctx.updateAttention(true, 'pending')
        }
        const control = button(page, name)
        await control.waitFor()
        await frame(page)
        if (!close) assert.ok(await focused(button(page, '同意本次')))
        assert.deepEqual([windowWrites, interactionWrites], [[], []])
        const guard = await guarded(page, control, key, flags)
        if (guard.clicks) await control.waitFor({ state: 'detached' })
        assert.deepEqual(
          { guard, writes: windowWrites.length },
          { guard: { blocked: true, clicks: 0 }, writes: 0 },
        )
        assert.equal(await control.isEnabled(), true)
        await Promise.all([page.waitForResponse('**/responses'), control.press(key)])
        await control.waitFor({ state: 'detached' })
        assert.equal(windowWrites.length, 1)
        const { body } = windowWrites[0]
        if (close) {
          assert.equal(body.dismiss, true)
          assert.ok(!body.answers && !body.choice)
        } else assert.equal(body.choice, name === '同意本次' ? 'accept' : 'decline')
      }),
  )
}

test('FE13.7 W18-351/352/353/354 the answer button cannot submit on the final IME candidate key', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, windowWrites } = ctx
    page.setDefaultTimeout(8000)
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    presentQuestions(ctx, [{ id: 'q', header: '合成', question: '请填写内容', isOther: true }], true)
    const panel = page.locator('.interaction-dock')
    await button(panel, '输入').click()
    const field = panel.getByPlaceholder('输入其他操作或答案')
    const submit = button(panel, '提交答案')
    await field.fill(' 保持空格 ')
    await field.dispatchEvent('compositionstart')
    await field.press('Enter')
    await field.dispatchEvent('compositionend')
    await frame(page)
    assert.deepEqual(windowWrites, [])
    assert.equal(await field.inputValue(), ' 保持空格 ')
    const guard = await guarded(page, submit, 'Enter', ime)
    if (guard.clicks) await submit.waitFor({ state: 'detached' })
    assert.deepEqual(
      { guard, writes: windowWrites.length },
      { guard: { blocked: true, clicks: 0 }, writes: 0 },
    )
    await Promise.all([page.waitForResponse('**/responses'), submit.press('Enter')])
    await submit.waitFor({ state: 'detached' })
    assert.equal(windowWrites.length, 1)
    assert.deepEqual(windowWrites[0].body.answers, { q: [' 保持空格 '] })
  }))
