import { active, assert, button, field, focused, fromProject, test } from './harness.mjs'
import { gone, workbench } from './workbench.mjs'

async function openConfirmation(key, action, archived = false) {
  const title = archived ? '归档行样例' : '普通行样例'
  const rename = action === '重命名'
  let observed
  await workbench(
    async ({ page: p, menu, open, statusFilter, sessionRow, lifecycleWrites, commandWrites }) => {
      if (archived) await statusFilter.selectOption('archived')
      else await open('项目 A')
      const entry = sessionRow(title)
      const anchor = entry.locator('.row-more')
      await anchor.waitFor()
      const heading = p.locator('.chat-heading h2')
      const initial = await heading.innerText()
      await anchor.focus()
      await p.keyboard.press(key)
      const group = entry.getByRole('group', { name: '会话快捷功能' })
      const target = button(group, action)
      await target.waitFor()
      if (archived) assert.equal(await button(group, '删除').count(), 0)
      assert.ok(await target.isEnabled())
      const count = await group.getByRole('button').count()
      for (let n = 0; n < count && !(await focused(target)); n++) await p.keyboard.press('Tab')
      await active(target)
      await p.keyboard.press(key)
      const modal = p.getByRole('dialog', { name: rename ? '重命名会话' : '永久删除会话', exact: true })
      const cancel = button(modal, '取消')
      await cancel.waitFor()
      assert.equal(await group.count(), 0)
      assert.equal(await menu.count(), 0)
      assert.equal(await modal.locator('strong').innerText(), title)
      if (!rename) {
        await active(cancel)
        assert.match(await modal.innerText(), /不可撤销/)
      }
      const value = rename
        ? await field(modal, '新名称').inputValue()
        : await button(modal, '确认删除').innerText()
      const id = await modal.locator('code').innerText()
      await cancel.click()
      await gone(modal)
      await active(anchor)
      assert.equal(await anchor.getAttribute('aria-expanded'), 'false')
      assert.equal(await heading.innerText(), initial)
      if (archived) assert.equal(await statusFilter.inputValue(), 'archived')
      assert.equal(await menu.count(), 0)
      observed = [id, value, lifecycleWrites.length, commandWrites.length]
    },
    { holdVersions: () => true },
    ({ created, row }) => created.push({ target: 'west', archived, thread: row('created-1', title) }),
    { expectedRows: archived ? 3 : 4 },
  )
  return observed
}

test('桌面普通行按回车打开改名表单，取消后原聊天不变', async () => {
  const result = await openConfirmation('Enter', '重命名')
  // CHECK refresh-inline-rename-enter
  assert.deepEqual(result, ['created-1', '普通行样例', 0, 0])
})

test('桌面普通行按空格打开改名表单，取消后原聊天不变', async () => {
  const result = await openConfirmation('Space', '重命名')
  // CHECK refresh-inline-rename-space
  assert.deepEqual(result, ['created-1', '普通行样例', 0, 0])
})

test('桌面归档行按回车打开改名表单，取消后仍在归档列表', async () => {
  const result = await openConfirmation('Enter', '重命名', true)
  // CHECK refresh-inline-archived-enter
  assert.deepEqual(result, ['created-1', '归档行样例', 0, 0])
})

test('桌面归档行按空格打开改名表单，取消后仍在归档列表', async () => {
  const result = await openConfirmation('Space', '重命名', true)
  // CHECK refresh-inline-archived-space
  assert.deepEqual(result, ['created-1', '归档行样例', 0, 0])
})

test('桌面普通行按回车仅打开删除确认并聚焦取消，未发送操作', async () => {
  const result = await openConfirmation('Enter', '删除')
  // CHECK refresh-inline-delete-enter
  assert.deepEqual(result, ['created-1', '确认删除', 0, 0])
})

test('桌面普通行按空格仅打开删除确认并聚焦取消，未发送操作', async () => {
  const result = await openConfirmation('Space', '删除')
  // CHECK refresh-inline-delete-space
  assert.deepEqual(result, ['created-1', '确认删除', 0, 0])
})

async function openPendingInBatch(key) {
  let observed
  await workbench(
    async ({
      page: p,
      sessionRow,
      open,
      windowWrites,
      interactionWrites,
      lifecycleWrites,
      commandWrites,
    }) => {
      const hide = button(p, '收起异步提问')
      const windows = p.locator('.interaction-window-stack')
      await hide.click()
      await gone(windows)
      await open('辅助项目')
      await button(p, '批量管理').click()
      await field(p, '批量操作').selectOption('archive')
      const kept = field(p, '选择会话 辅助项目')
      await kept.check()
      const entry = sessionRow('项目 A')
      const blocked = field(p, '选择会话 项目 A')
      const quick = button(entry, '快捷处理 项目 A')
      await entry.locator('input:disabled').waitFor()
      assert.ok(await blocked.isDisabled())
      assert.equal(await entry.locator('.row-more').count(), 0)
      await quick.focus()
      await active(quick)
      await p.keyboard.press(key)
      const question = windows.getByText('核对批量中的待办', { exact: true }).first()
      await question.waitFor()
      assert.equal(await p.locator('.chat-heading h2').innerText(), '辅助项目')
      assert.ok(await button(p, '关闭批量管理').isVisible())
      assert.ok(await kept.isChecked())
      const text = await question.innerText()
      await hide.click()
      await gone(windows)
      observed = [
        text,
        await kept.isChecked(),
        await blocked.isChecked(),
        windowWrites.length + interactionWrites.length + lifecycleWrites.length + commandWrites.length,
      ]
    },
    {},
    async (ctx) => {
      const { presentQuestions } = await fromProject('tests/workspace/question-cards.mjs')
      presentQuestions(
        ctx,
        [{ id: 'inline', header: '提问', question: '核对批量中的待办', isOther: true, options: [] }],
        false,
        true,
      )
    },
  )
  return observed
}

test('批量模式下按回车处理行内待办，保留已勾选的另一行', async () => {
  const result = await openPendingInBatch('Enter')
  // CHECK refresh-inline-batch-enter
  assert.deepEqual(result, ['核对批量中的待办', true, false, 0])
})

test('批量模式下按空格处理行内待办，保留已勾选的另一行', async () => {
  const result = await openPendingInBatch('Space')
  // CHECK refresh-inline-batch-space
  assert.deepEqual(result, ['核对批量中的待办', true, false, 0])
})
