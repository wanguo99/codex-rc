import assert from 'node:assert/strict'
import { button, check } from './registry_fixture.mjs'
import { details, dialog, task } from './task_fixture_pair.mjs'

await task(async (page, activate) => {
  await details(page, activate, button(page.locator('.chat-header'), '工作计划'), 'plan')
  const plan = dialog(page, '工作计划')
  await plan.focus()
  const read = () =>
    plan.evaluate((el) => ({
      box: [el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight],
      focus: document.activeElement === el,
      memory: JSON.parse(localStorage.getItem('rc.planSize')),
      scroll: [window.scrollX, window.scrollY],
      event: window.planKey,
    }))
  const initial = await read()
  assert.equal(initial.memory, null)
  await plan.evaluate((el) => {
    el.addEventListener('keydown', (event) => {
      if (event.key !== 'Shift')
        window.planKey = [
          event.key,
          event.shiftKey,
          event.defaultPrevented,
          event.target === el,
          event.isTrusted,
        ]
    })
  })
  async function press(label, key, shift, delta) {
    const before = await read()
    assert.ok(before.focus)
    await page.keyboard.press((shift ? 'Shift+' : '') + key)
    const after = await read()
    const expected = delta ? before.box.map((v, i) => v + delta[i]) : initial.box
    assert.deepEqual(after.event, [key, shift, true, true, true])
    assert.deepEqual(after.scroll, before.scroll)
    assert.deepEqual(after.memory, shift ? expected.slice(2) : delta ? before.memory : null)
    assert.deepEqual(after.box, expected)
    check(
      label,
      after.focus,
      key + ' [x,y,w,h] ' + before.box + ' → ' + after.box + '，保留焦点并阻止默认滚动',
    )
  }
  await press('W19-031', 'ArrowLeft', false, [-24, 0, 0, 0])
  await press('W19-033', 'ArrowUp', false, [0, -24, 0, 0])
  await press('W19-032', 'ArrowRight', false, [24, 0, 0, 0])
  await press('W19-034', 'ArrowDown', false, [0, 24, 0, 0])
  // F18-011. These size checks must not certify the conflicting W19-491/495/499/503 movement rows.
  await press('FE13.plan.resize.left', 'ArrowLeft', true, [-24, 0, 24, 0])
  await press('FE13.plan.resize.up', 'ArrowUp', true, [0, 0, 0, -24])
  await press('FE13.plan.reset', 'Home', false)
  await press('FE13.plan.resize.right', 'ArrowRight', true, [24, 0, -24, 0])
  await press('FE13.plan.resize.down', 'ArrowDown', true, [0, 0, 0, 24])
  await press('W19-035', 'Home', false)
})
