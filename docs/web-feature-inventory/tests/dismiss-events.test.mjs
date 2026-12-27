import { assert, button, component, shell, test } from './harness.mjs'
import { tick } from './workbench.mjs'

async function attempt(p, selector, cancel) {
  const target = p.locator(selector)
  await target.waitFor()
  await target.evaluate((node, cancel) => {
    const fire = (type) =>
      node.dispatchEvent(
        new PointerEvent(type, {
          isPrimary: true,
          pointerId: 89,
          pointerType: 'touch',
          button: 0,
          cancelable: true,
          bubbles: true,
        }),
      )
    fire('pointerdown')
    if (cancel) fire('pointercancel')
    fire('pointerup')
    fire('click')
  }, cancel)
  await tick(p)
}

for (const name of ['用户资料', '修改密码', '找回设置']) {
  test(name + '点按遮罩途中收到系统取消，随后抬起并合成点击仍留在当前面板', async (t) => {
    const { page: p, origin } = await shell(t, { user: 'demo' })
    await p.goto(origin)
    await button(p, /用户账户菜单$/).click()
    await p.getByRole('menuitem', { name: '用户资料' }).click()
    if (name !== '用户资料') await button(p, name).click()
    const panel = p.getByRole('dialog', { name, exact: true })
    await panel.waitFor()
    await attempt(p, '.modal-scrim', true)
    // CHECK cancelled-profile-scrim
    assert.ok(await panel.isVisible())
    await attempt(p, '.modal-scrim', false)
    await panel.waitFor({ state: 'detached' })
  })
}

const subjects = [
  'TableReader',
  'LifecycleDialog',
  'ModelPermissionsDialog',
  'WorkspaceDialog',
  'workspace/OperationHistoryPanel',
  'workspace/SessionMenuFrame',
  'workspace/WorkspaceModal',
  'workspace/WorkspacePanel',
]
for (const name of subjects) {
  test('组件遮罩在系统取消后忽略迟到的抬手与点击，正常点按只关闭一次 · ' + name, async (t) => {
    const p = await component(t)
    await p.evaluate(async (name) => {
      const sample = { id: 'sample', title: '主对话', needsAttention: false, model: 'test' }
      const targets = [{ target: 'fixture', label: '示例', epoch: 'one' }]
      const readModels = async () => ({ available: true, items: [] })
      const empty = async () => ({ items: [], nextCursor: null, complete: true })
      const config = {
        TableReader: { rows: [['单元格']], header: false, truncated: false },
        LifecycleDialog: {
          thread: sample,
          archived: true,
          action: 'unarchive',
          environment: '示例',
          perform: async () => false,
          inspect: async () => ({}),
        },
        ModelPermissionsDialog: {
          thread: sample,
          canChange: true,
          readModels,
          readProfiles: async () => ({ items: [], current: null }),
        },
        WorkspaceDialog: {
          scoped: {
            targets,
            initialTarget: 'fixture',
            models: readModels,
            read: empty,
            pending: () => [],
            browse: empty,
          },
        },
        OperationHistoryPanel: {
          targets,
          initialTarget: 'fixture',
          known: () => [],
          loadPage: empty,
          review: async () => ({}),
        },
        SessionMenuFrame: { title: '会话', environment: '示例' },
        WorkspaceModal: { label: '确认' },
        WorkspacePanel: { title: '示例', mobile: true, closeLabel: '关闭' },
      }[name.split('/').at(-1)]
      await window.mount(name + '.vue', config, {}, ['close'])
    }, name)
    const selector = name.endsWith('/WorkspacePanel') ? '.workspace-panel-scrim' : '.modal-scrim'
    await attempt(p, selector, true)
    // CHECK cancelled-component-scrim
    assert.deepEqual(await p.evaluate(() => calls), [])
    await attempt(p, selector, false)
    // CHECK valid-component-scrim
    assert.deepEqual(await p.evaluate(() => calls), [['close']])
  })
}

test('图片查看器未缩放时取消背景触摸后仍保持图片，下一次完整点按可关', async (t) => {
  const p = await component(t)
  await p.evaluate(async () =>
    window.mount(
      'ImageViewer.vue',
      { src: 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==' },
      {},
      ['close'],
    ),
  )
  await attempt(p, '.image-stage', true)
  // CHECK cancelled-image-scrim
  assert.deepEqual(await p.evaluate(() => calls), [])
  await attempt(p, '.image-stage', false)
  assert.deepEqual(await p.evaluate(() => calls), [['close']])
})

test('提示词弹窗按下后取消保留编辑，下一次完整点击才收起', async (t) => {
  const p = await component(t)
  await p.evaluate(async () =>
    window.mount('ComposerInput.vue', {
      templates: ['第一项'],
      modelValue: '',
      disabled: false,
      canSendTemplate: true,
      inputHistory: [],
      placeholder: '输入',
    }),
  )
  await button(p, '常用提示词').click()
  await attempt(p, '.template-scrim', true)
  // CHECK cancelled-prompts-scrim
  assert.ok(await p.locator('.template-scrim').isVisible())
  await attempt(p, '.template-scrim', false)
  await p.locator('.template-scrim').waitFor({ state: 'detached' })
})
