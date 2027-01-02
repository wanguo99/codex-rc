import { assert, button, component, field, focused, test } from '../harness.mjs'
import { progress, sample } from '../refresh-plan-progress.mjs'

// The focused button receives native keyboard activation. Enter inside the editor is a separate path.
async function press(page, label, key) {
  const target = button(page, label)
  await target.focus()
  assert.ok(await focused(target))
  await page.keyboard.press(key)
}

for (const key of ['Enter', 'Space']) {
  test('重新制定目标，焦点按钮按 ' + key + ' 分别打开、还原、取消和确认', async (t) => {
    const p = await component(t)
    const editor = field(p, '目标内容')
    const start = '重新制定目标'
    const confirm = '确认替换目标'
    const previous = '待核对的目标'
    await progress(p)
    await press(p, start, key)
    // CHECK redraft-open
    assert.equal(await editor.inputValue(), previous)
    assert.ok(await button(p, confirm).isDisabled())
    assert.deepEqual((await sample(p)).changes, [])
    await editor.fill('等待还原')
    await press(p, '还原原文', key)
    // CHECK redraft-restore
    assert.equal(await editor.inputValue(), previous)
    assert.ok(await button(p, '还原原文').isDisabled())
    assert.ok(await button(p, confirm).isDisabled())
    assert.deepEqual((await sample(p)).changes, [])
    await editor.fill('不保留的修改')
    await press(p, '取消', key)
    // CHECK redraft-cancel
    assert.equal(await editor.count(), 0)
    assert.deepEqual((await sample(p)).changes, [])
    await press(p, start, key)
    assert.equal(await editor.inputValue(), previous)
    await editor.fill('  键盘提交的合成目标  ')
    await press(p, confirm, key)
    await button(p, start).waitFor()
    const { reads, controls, changes, reviews } = await sample(p)
    // CHECK redraft-commit
    assert.deepEqual(changes, [
      {
        change: 'edit',
        replaceIfIdle: true,
        expectedUpdatedAt: 31,
        expectedRevision: 'b'.repeat(64),
        objective: '键盘提交的合成目标',
      },
    ])
    assert.deepEqual([controls, reads, reviews], [1, ['goal', 'goal'], []])
  })
}
