import { assert, button, component, field, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

async function open(t, items, options = {}) {
  const p = await component(t, options)
  await p.evaluate(async (templates) => {
    await window.mount(
      'ComposerInput.vue',
      {
        templates,
        modelValue: '',
        disabled: false,
        canSendTemplate: true,
        inputHistory: [],
        placeholder: '输入',
        'onUpdate:templates': (v) => {
          window.props.templates = v
        },
      },
      {},
      ['sendTemplate'],
    )
  }, items)
  await button(p, '常用提示词').click()
  const panel = p.getByRole('dialog', { name: '常用提示词' })
  const list = panel.locator('.template-list')
  return { p, panel, list, choices: list.locator('.template-choice'), add: button(panel, /添加常用提示词/) }
}

test('W15 异常长提示词不准直接发送，独立提交重新核对空白、容量、忙碌和长度', async (t) => {
  const large = '例'.repeat(2001)
  const { p, panel, choices, add } = await open(t, [large, '示例'])
  await choices.first().click()
  const warning = panel.getByText('上限 2000 字，已超出 1 字。')
  await warning.waitFor()
  // CHECK proof-mid-prompt-too-long
  assert.ok(await warning.isVisible())
  assert.deepEqual(await p.evaluate(() => window.calls), [])
  const editor = field(panel, '新的常用提示词')
  for (const reason of ['空白', '上限', '满额', '保存中']) {
    await p.evaluate(() => {
      window.props.templates = ['示例']
    })
    await add.click()
    await editor.fill(reason === '空白' ? ' \u001d ' : reason === '上限' ? large : '新内容')
    const before = await p.evaluate(async (reason) => {
      if (reason === '满额') window.props.templates = Array.from({ length: 20 }, (_, i) => '第' + i + '项')
      if (reason === '保存中') {
        window.props.templates = ['示例']
        window.props.templateLibrary = {
          ready: { value: true },
          busy: { value: true },
          error: { value: '' },
          save: async () => {
            window.calls.push('save')
            return true
          },
        }
      }
      await Vue.nextTick()
      return [...window.props.templates]
    }, reason)
    const notice = panel.getByText('常用提示词最多 20 条，每条 1–2000 字。')
    assert.equal(await notice.count(), 0)
    await panel.locator('form').dispatchEvent('submit', { cancelable: true, bubbles: true })
    await notice.waitFor()
    // CHECK proof-mid-prompt-validate
    assert.deepEqual(await p.evaluate(() => [window.props.templates, window.calls]), [before, []], reason)
    assert.ok(await editor.isVisible())
    await button(panel, '取消').click()
  }
})

test('W15 鼠标移动到 7 像素才排序，邻项动画和临时位置在取消后清空', () =>
  workbench(
    async ({ page: p, open, commandWrites, promptLibraries }) => {
      await open()
      await button(p, '常用提示词').click()
      const choices = p.locator('.template-list .template-choice')
      await choices.last().waitFor()
      await p.emulateMedia({ reducedMotion: 'no-preference' })
      await p.evaluate(() => {
        const original = Element.prototype.animate
        window.slides = []
        Element.prototype.animate = function (frames, options) {
          if (this.matches('.template-option'))
            slides.push([
              this.querySelector('.template-choice').textContent,
              options.duration,
              frames[1].transform,
            ])
          return original.call(this, frames, options)
        }
      })
      const first = await choices.first().boundingBox()
      const end = await choices.last().boundingBox()
      const ghost = p.locator('.drag-preview')
      await p.mouse.move(first.x + 10, first.y + 10)
      await p.mouse.down()
      await p.mouse.move(first.x + 16, first.y + 10)
      // CHECK proof-mid-press-threshold
      assert.equal(await ghost.count(), 0)
      await p.mouse.move(first.x + 17, first.y + 10)
      await ghost.waitFor()
      assert.equal(await ghost.evaluate((el) => el.inert), true)
      await p.mouse.move(end.x + 10, end.y + 10)
      const order = p.locator('.template-list .template-option')
      // CHECK proof-mid-prompt-animate
      assert.deepEqual(await p.evaluate(() => slides), [
        ['乙', 190, 'none'],
        ['丙', 190, 'none'],
      ])
      assert.deepEqual(await order.evaluateAll((rows) => rows.map((r) => r.style.order)), ['2', '0', '1'])
      await p.keyboard.press('Escape')
      await p.mouse.up()
      await gone(ghost)
      if (!(await choices.count())) await button(p, '常用提示词').click()
      await choices.first().waitFor()
      // CHECK proof-mid-prompt-esc
      assert.deepEqual(await order.evaluateAll((rows) => rows.map((r) => r.style.order)), ['', '', ''])
      assert.equal(await p.locator('[data-drag-slot],.sorting-rows').count(), 0)
      assert.deepEqual(promptLibraries[0], { revision: 0, items: ['甲', '乙', '丙'] })
      assert.equal(commandWrites.length, 0)
    },
    {},
    ({ promptLibraries }) => {
      promptLibraries[0].items = ['甲', '乙', '丙']
    },
  ))

test('W15 触摸短滑恰好达到阈值，保留原生滚动，随后生成的指针点击不会发送', async (t) => {
  const { p, choices, panel } = await open(t, ['示例一', '示例二'], phone)
  const result = await choices.first().evaluate((el) => {
    el.setPointerCapture = () => {}
    el.hasPointerCapture = () => true
    const emit = (type, y) =>
      el.dispatchEvent(
        new PointerEvent(type, {
          pointerId: 10,
          pointerType: 'touch',
          isPrimary: true,
          button: 0,
          bubbles: true,
          cancelable: true,
          clientX: 30,
          clientY: y,
        }),
      )
    emit('pointerdown', 20)
    const allowed = emit('pointermove', 27)
    const native = el.dispatchEvent(new Event('touchmove', { cancelable: true, bubbles: true }))
    emit('pointerup', 27)
    const clicked = el.dispatchEvent(new MouseEvent('click', { detail: 1, cancelable: true, bubbles: true }))
    return [allowed, native, clicked]
  })
  // CHECK proof-mid-prompt-swipe
  assert.deepEqual(result, [true, true, false])
  assert.deepEqual(await p.evaluate(() => window.calls), [])
  assert.ok(await panel.isVisible())
  await choices.first().tap()
  assert.deepEqual(await p.evaluate(() => window.calls), [['sendTemplate', '示例一']])
})

test('W15 长提示词横向换行，新增区改变高度后重测并保持列表内部的滚动位置', async (t) => {
  const items = Array.from({ length: 12 }, (_, i) => '第' + i + '项\n' + 'x'.repeat(130))
  const { p, list, choices, add, panel } = await open(t, items, phone)
  await choices.first().waitFor()
  await tick(p)
  const before = await list.evaluate((el) => [el.clientHeight, el.scrollHeight])
  const first = choices.first()
  // CHECK proof-mid-prompt-wrap
  assert.equal(await first.innerText(), items[0])
  assert.ok(await first.evaluate((el) => el.clientHeight > 60 && el.scrollWidth <= el.clientWidth))
  assert.ok(before[1] > before[0])
  await list.hover()
  await p.mouse.wheel(0, 160)
  await p.waitForFunction(() => document.querySelector('.template-list').scrollTop > 0)
  const top = await list.evaluate((el) => el.scrollTop)
  await add.click()
  await field(panel, '新的常用提示词').waitFor()
  await tick(p)
  // CHECK proof-mid-prompt-fit
  assert.ok((await list.evaluate((el) => el.clientHeight)) < before[0])
  assert.equal(await list.evaluate((el) => el.scrollTop), top)
  assert.equal(await p.evaluate(() => window.scrollY), 0)
  await button(panel, '取消').click()
  await tick(p)
  assert.equal(await list.evaluate((el) => el.clientHeight), before[0])
  assert.equal(await list.evaluate((el) => el.scrollTop), top)
})

for (const finish of ['pointerup', 'pointercancel']) {
  test('W15 长按排序后拦截首个合成点击，允许再次点按 · ' + finish, async (t) => {
    const { p, choices, panel } = await open(t, ['示例一', '示例二'], phone)
    const option = choices.first()
    await option.evaluate((el) => {
      el.setPointerCapture = () => {}
      el.hasPointerCapture = () => true
      window.pointer = (type) =>
        el.dispatchEvent(
          new PointerEvent(type, {
            pointerId: 20,
            pointerType: 'touch',
            isPrimary: true,
            button: 0,
            bubbles: true,
            cancelable: true,
            clientX: 34,
            clientY: 45,
          }),
        )
      window.pointer('pointerdown')
    })
    await p.locator('.sorting-rows').first().waitFor()
    const after = await option.evaluate((el, finish) => {
      const allowed = el.dispatchEvent(new Event('touchmove', { cancelable: true, bubbles: true }))
      window.pointer(finish)
      const clicked = el.dispatchEvent(
        new MouseEvent('click', { detail: 1, cancelable: true, bubbles: true }),
      )
      return [allowed, clicked, window.calls]
    }, finish)
    // CHECK auto-prompt-suppress
    assert.deepEqual(after, [false, false, []])
    assert.ok(await panel.isVisible())
    await option.tap()
    // CHECK auto-prompt-rearm
    assert.deepEqual(await p.evaluate(() => window.calls), [['sendTemplate', '示例一']])
  })
}

test('W15 长按后取消，键盘回车产生的零次数点击仍能选中提示词', async (t) => {
  const { p, choices } = await open(t, ['示例一', '示例二'], phone)
  const option = choices.first()
  await option.evaluate((el) => {
    el.setPointerCapture = () => {}
    el.hasPointerCapture = () => true
    el.dispatchEvent(
      new PointerEvent('pointerdown', {
        pointerId: 35,
        pointerType: 'touch',
        isPrimary: true,
        button: 0,
        bubbles: true,
      }),
    )
  })
  await p.locator('.sorting-rows').first().waitFor()
  await option.dispatchEvent('pointercancel', { pointerId: 35, pointerType: 'touch', isPrimary: true })
  await option.press('Enter')
  // CHECK auto-prompt-enter
  assert.deepEqual(await p.evaluate(() => window.calls), [['sendTemplate', '示例一']])
})
