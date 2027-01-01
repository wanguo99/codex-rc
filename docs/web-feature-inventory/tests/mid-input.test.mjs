import { active, assert, button, component, field, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

async function composer(t, options = {}) {
  const p = await component(t, options)
  await p.evaluate(async () => {
    window.readCount = 0
    await window.mount('ComposerInput.vue', {
      modelValue: '原稿',
      templates: [],
      disabled: false,
      inputHistory: Array.from({ length: 10 }, (_, i) => '历史项' + (i + 1)),
      canSendTemplate: true,
      hasOlderInputs: true,
      placeholder: '模拟',
      loadInputHistory: async () => {
        window.readCount++
        return []
      },
      'onUpdate:modelValue': (v) => {
        window.props.modelValue = v
      },
    })
  })
  return { p, input: field(p, '会话消息输入') }
}

test('W15 改变字体、方向和制表宽度后按真实样式测量，测量框不留正文或焦点', async (t) => {
  const { p, input } = await composer(t)
  await input.fill('首段\t编辑中的文字')
  await input.evaluate((el) => {
    Object.assign(el.style, {
      direction: 'rtl',
      letterSpacing: '3px',
      tabSize: '7',
      wordSpacing: '5px',
      fontStyle: 'italic',
      fontWeight: '700',
      whiteSpace: 'pre-wrap',
      padding: '10px',
      textIndent: '6px',
      border: '2px solid black',
    })
    window.dispatchEvent(new Event('resize'))
  })
  await tick(p)
  const sizing = await input.evaluate((el) => {
    const probe = document.querySelector('body > textarea[aria-hidden]')
    const attrs = [
      'direction',
      'letter-spacing',
      'word-spacing',
      'tab-size',
      'font-style',
      'font-weight',
      'white-space',
      'padding',
      'text-indent',
      'border-width',
      'border-style',
    ]
    const values = (target) => attrs.map((name) => getComputedStyle(target).getPropertyValue(name))
    return {
      input: values(el),
      probe: values(probe),
      other: [probe.readOnly, probe.value, probe.tabIndex, probe.wrap === el.wrap],
    }
  })
  // CHECK mid-input-ruler
  assert.deepEqual(sizing.probe, sizing.input)
  assert.deepEqual(sizing.input.slice(0, 4), ['rtl', '3px', '5px', '7'])
  assert.deepEqual(sizing.other, [true, '', -1, true])
  await active(input)
})

test('W15 最旧第十条不再交给外层按键处理，也不请求更早页面', async (t) => {
  const { p, input } = await composer(t, phone)
  for (let i = 0; i < 10; i++) await input.press('ArrowUp')
  assert.equal(await input.inputValue(), '历史项10')
  assert.ok(await button(p, '上一条历史输入').isDisabled())
  const state = await input.evaluate((el) => {
    let bubbled = false
    window.addEventListener(
      'keydown',
      () => {
        bubbled = true
      },
      { once: true },
    )
    const ev = new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true, cancelable: true })
    el.dispatchEvent(ev)
    return [ev.defaultPrevented, bubbled, readCount, el.value, el.selectionStart]
  })
  // CHECK mid-input-boundary
  assert.deepEqual(state, [true, false, 0, '历史项10', 5])
  await input.press('Escape')
  assert.equal(await input.inputValue(), '原稿')
})

const seed = ({ promptLibraries }) => {
  promptLibraries[0].items = ['条目甲', '条目乙', '条目丙']
}
test('W15 未选会话时按上下键仍可重排提示词，回车不发消息', () =>
  workbench(
    async ({ page: p, promptLibraries, commandWrites }) => {
      await button(p, '常用提示词').click()
      const item = button(p, '条目甲')
      const choices = p.locator('.template-choice')
      assert.equal(await item.getAttribute('aria-disabled'), 'true')
      assert.equal(await p.locator('.composer-editor').count(), 0)
      await item.press('ArrowDown')
      await choices.nth(1).filter({ hasText: '条目甲' }).waitFor()
      // CHECK mid-input-library-down
      assert.deepEqual(promptLibraries[0].items, ['条目乙', '条目甲', '条目丙'])
      await item.press('ArrowUp')
      await choices.first().filter({ hasText: '条目甲' }).waitFor()
      // CHECK mid-input-library-up
      assert.deepEqual(promptLibraries[0].items, ['条目甲', '条目乙', '条目丙'])
      await item.press('Enter')
      assert.ok(await item.isVisible())
      assert.equal(promptLibraries[0].revision, 2)
      assert.equal(commandWrites.length, 0)
    },
    {},
    seed,
  ))

test('W15 新增编辑中删除单项或清空原列表，仍保留未保存的编辑内容并回焦', () =>
  workbench(
    async ({ page: p, open, input, promptLibraries, commandWrites }) => {
      await open()
      await input.fill('聊天原稿')
      await button(p, '常用提示词').click()
      await button(p, /添加常用提示词/).click()
      const editor = field(p, '新的常用提示词')
      await editor.fill('待保存提示词')
      await button(p, '移除常用提示词').nth(1).click()
      await gone(button(p, '条目乙'))
      await active(editor)
      // CHECK mid-input-remove
      assert.deepEqual(
        [await editor.inputValue(), promptLibraries[0].items],
        ['待保存提示词', ['条目甲', '条目丙']],
      )
      await button(p, '清空常用提示词').click()
      await p.getByText('暂无常用提示词，点击下方添加。').waitFor()
      await active(editor)
      // CHECK mid-input-clear
      assert.deepEqual([await editor.inputValue(), promptLibraries[0].items], ['待保存提示词', []])
      await button(p, '添加').click()
      await p.getByText('已添加。').waitFor()
      assert.deepEqual(promptLibraries[0], { revision: 3, items: ['待保存提示词'] })
      assert.equal(await input.inputValue(), '聊天原稿')
      assert.equal(commandWrites.length, 0)
    },
    {},
    seed,
  ))

test('W15 删除、清空或排序回执冲突均只刷新一次，保留交互入口和未提交文本', () =>
  workbench(
    async ({ page: p, open, promptLibraries, commandWrites }) => {
      await open()
      const ops = []
      await p.route('**/api/v2/prompts', (r) => {
        if (r.request().method() === 'GET') return r.fallback()
        ops.push(r.request().postDataJSON())
        const lib = promptLibraries[0]
        lib.revision++
        lib.items = ['条目甲', '条目乙', '同步项' + lib.revision]
        return r.fulfill({ status: 409, json: { detail: '合成版本冲突' } })
      })
      await button(p, '常用提示词').click()
      await button(p, /添加常用提示词/).click()
      const editor = field(p, '新的常用提示词')
      await editor.fill('待维护内容')
      const alert = p.getByText('提示词已更新，请核对列表后重新保存。')
      for (const [name, run] of [
        ['删除', () => button(p, '移除常用提示词').nth(1).click()],
        ['清空', () => button(p, '清空常用提示词').click()],
        ['重排', () => button(p, '条目甲').press('ArrowDown')],
      ]) {
        const before = ops.length
        await run()
        await button(p, '同步项' + (before + 1)).waitFor()
        await alert.waitFor()
        // CHECK mid-input-edit-conflict
        assert.equal(await editor.inputValue(), '待维护内容', name)
        assert.equal(ops.length, before + 1)
      }
      assert.deepEqual(ops, [
        { revision: 0, items: ['条目甲', '条目丙'] },
        { revision: 1, items: [] },
        { revision: 2, items: ['条目乙', '条目甲', '同步项2'] },
      ])
      assert.equal(commandWrites.length, 0)
    },
    {},
    seed,
  ))

test('W17 历史文字存在选区时 Escape 可以交给停止确认，撤销后折叠选区再恢复原稿', () =>
  workbench(
    async ({ page: p, open, input, commandWrites }) => {
      await open()
      await button(p, '■ 停止').waitFor()
      await p.getByText('项目 A 最近消息', { exact: true }).waitFor()
      await input.fill('合成草稿')
      await input.press('ArrowUp')
      assert.equal(await input.inputValue(), '历史输入 A')
      const stop = p.getByRole('dialog', { name: '停止当前任务？' })
      const choose = () => input.evaluate((el) => el.setSelectionRange(0, 2))
      await choose()
      await input.press('Escape')
      // CHECK mid-input-selected-stop
      await stop.waitFor()
      assert.equal(await input.inputValue(), '历史输入 A')
      await p.keyboard.press('Escape')
      await gone(stop)
      await active(input)
      await button(p, '窗口内全屏').click()
      await choose()
      await input.press('Escape')
      await button(p, '窗口内全屏').waitFor()
      // CHECK mid-input-selected-full
      assert.equal(await input.inputValue(), '历史输入 A')
      assert.equal(await stop.count(), 0)
      await input.evaluate((el) => el.setSelectionRange(2, 2))
      await input.press('Escape')
      // CHECK mid-input-collapsed
      assert.equal(await input.inputValue(), '合成草稿')
      assert.equal(await stop.count(), 0)
      assert.equal(commandWrites.length, 0)
    },
    {},
    ({ a }) => Object.assign(a, { status: 'active', activeTurnId: 'steady' }),
  ))

test('W17 同一待查编号只给原代次发布账本已接受的消息状态，其他动作不能提前撤下气泡', async (t) => {
  const p = await component(t)
  const states = await p.evaluate(async () => {
    const { useCommands } = await import('/src/workspace/commandStore.ts')
    const { operationStorageKey } = await import('/src/browserStorage.ts')
    const owner = { principalId: 'fixture', workspaceId: 'scope', deviceId: 'device' }
    const original = { target: 'east', threadId: 'shared', epoch: 'before' }
    const selected = Vue.ref({ ...original, epoch: 'after' })
    const key = operationStorageKey(owner, 'command')
    const id = 'fixture-attempt'
    sessionStorage.setItem(key, JSON.stringify([{ ...original, id, action: 'message' }]))
    let commands
    const seen = []
    const app = Vue.createApp({
      setup() {
        commands = useCommands(
          {},
          owner,
          selected,
          Vue.ref(false),
          () => false,
          () => true,
          () => {},
          (record, scope) => seen.push([record.action, record.state, scope.epoch]),
        )
        return () => Vue.h('div')
      },
    })
    app.mount('#app')
    const review = (action, state, scope = selected.value) =>
      commands.reviewKnown(scope, { id, action, state })
    review('message', 'unknown', { ...original, threadId: 'different' })
    review('interrupt', 'confirmed')
    const noPrior = [commands.pending.value.length, seen.length]
    review('message', 'awaiting_confirmation')
    review('interrupt', 'confirmed')
    const pending = commands.pending.value.length
    review('message', 'rejected')
    const after = [
      commands.pending.value.length,
      commands.error.value,
      JSON.parse(sessionStorage.getItem(key)),
    ]
    app.unmount()
    return { noPrior, pending, seen, after }
  })
  // CHECK mid-input-unmatched
  assert.deepEqual(states.noPrior, [1, 0])
  // CHECK mid-input-epoch
  assert.deepEqual(states.seen, [
    ['message', 'awaiting_confirmation', 'before'],
    ['message', 'awaiting_confirmation', 'before'],
    ['message', 'rejected', 'before'],
  ])
  assert.equal(states.pending, 1)
  assert.deepEqual(states.after, [0, '', []])
})
