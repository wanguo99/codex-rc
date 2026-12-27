import { test, assert, component, mount, patch, emitted, field } from './harness.mjs'
import { workbench } from './workbench.mjs'

test('主工作台不注入独立的恢复排序项和动作筛选项', () =>
  workbench(async ({ page }) => {
    const sort = field(page, '会话排序')
    await sort.waitFor()
    // CHECK kept-sort-absent
    assert.equal(await sort.locator('option[value="reset"]').count(), 0)
    const group = field(page, '筛选类型')
    await group.selectOption('status')
    // CHECK kept-action-absent
    assert.deepEqual(
      await field(page, '筛选值')
        .locator('option')
        .evaluateAll((opts) => opts.map((o) => o.value)),
      ['all', 'attention', 'loaded', 'active', 'unread', 'error', 'unloaded', 'archived'],
    )
  }))

test('独立装配的列表组件只转发排序事件，筛选动作项则恢复旧选项', async (t) => {
  const p = await component(t)
  await mount(
    p,
    'workspace/WorkspaceListActions.vue',
    {
      mobile: false,
      quickTarget: null,
      canBatch: false,
      canCreate: false,
      createDisabled: false,
      batchOpen: false,
      batchBusy: false,
      sort: 'manual',
      sortOptions: [{ id: 'manual', label: '手动' }],
      searchOpen: false,
      scanTitle: '扫描',
      scanLabel: '扫描',
      scanning: false,
      scanDisabled: false,
    },
    ['sort'],
  )
  assert.equal(await p.locator('.list-actions.no-batch').count(), 1)
  assert.equal(await p.getByRole('button', { name: '批量管理' }).count(), 0)
  const sort = field(p, '会话排序')
  assert.equal(await sort.locator('option').count(), 1)
  await patch(p, { resetSort: true })
  await sort.selectOption('reset')
  // CHECK kept-sort
  assert.deepEqual(
    await p.evaluate(() => window.calls.map(([k, event]) => [k, event.type, event.target.value])),
    [['sort', 'change', 'reset']],
  )
  await mount(
    p,
    'workspace/WorkspaceSessionFilters.vue',
    {
      groups: [
        {
          kind: 'device',
          label: '设备',
          options: [
            { label: '某设备', value: 'one' },
            { label: '辅助动作', value: 'action', action: true },
          ],
        },
      ],
      selection: { kind: 'device', value: 'one' },
    },
    ['value'],
  )
  const value = field(p, '筛选值')
  await value.selectOption('action')
  // CHECK kept-action
  assert.deepEqual(await emitted(p), [['value', 'action']])
  assert.equal(await value.inputValue(), 'one')
})
