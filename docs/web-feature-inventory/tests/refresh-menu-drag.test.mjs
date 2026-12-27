import { assert, button, component, emitted, focused, patch, test } from './harness.mjs'
import { gone, tick } from './workbench.mjs'

const order = 'pin rename mute copyId search details plan goal children copyResume unarchive delete'.split(
  ' ',
)
const rows = (p) => p.locator('.session-menu-editor li[data-action]')
const ids = (p) => rows(p).evaluateAll((nodes) => nodes.map((el) => el.dataset.action))

async function setup(t, short = false) {
  const p = await component(t)
  await p.evaluate(
    async ({ order, short }) => {
      const choices = [
        '置顶会话',
        '重命名',
        '会话勿扰',
        '复制会话 ID',
        '查找消息',
        '会话详情',
        '工作计划',
        '任务目标',
        '子智能体',
        '复制终端恢复命令',
        '恢复归档',
        '永久删除',
      ]
      const current = short ? ['pin'] : order
      const root = document.querySelector('#app')
      root.className = 'session-menu-body'
      root.style.cssText = 'height:400px;width:348px;overflow:auto;margin:50px;'
      await window.mount(
        'workspace/SessionMenuEditor.vue',
        {
          actions: current,
          initial: current,
          orderOnly: !short,
          catalog: order.map((id, i) => ({ id, label: choices[i], icon: 'M0 0' })),
          saving: false,
          error: '',
        },
        {},
        ['cancel', 'save'],
      )
      root.addEventListener(
        'pointerdown',
        (e) => {
          window.activePointer = e.pointerId
        },
        true,
      )
    },
    { order, short },
  )
  return p
}
async function down(p, index = 0) {
  const item = rows(p).nth(index)
  const grip = item.locator('.grip')
  await grip.scrollIntoViewIfNeeded()
  const rect = await grip.boundingBox()
  const x = rect.x + rect.width / 2,
    y = rect.y + rect.height / 2
  await p.mouse.move(x, y)
  await p.mouse.down()
  return { grip, x, y }
}
const locks = (p) => p.locator('.session-menu-editor footer button:disabled').count()
const release = async (p) => {
  await p.mouse.up()
  await gone(p.locator('.dragging'))
  assert.equal(await rows(p).evaluateAll((nodes) => nodes.filter((el) => el.style.transform).length), 0)
}

test('主鼠标捕获、门槛、异指过滤、相邻预览及松手后的顺序与焦点', async (t) => {
  const p = await setup(t)
  const { grip, x, y } = await down(p)
  const pitch = await rows(p).evaluateAll((nodes) => nodes[1].offsetTop - nodes[0].offsetTop)
  // CHECK refresh-menu-drag-lock
  assert.equal(await locks(p), 3)
  assert.ok(await focused(grip))
  assert.ok(await grip.evaluate((el) => el.hasPointerCapture(window.activePointer)))
  await grip.press('ArrowDown')
  await p.mouse.move(x, y + 2)
  // CHECK refresh-menu-drag-threshold
  assert.equal(await p.locator('.dragging').count(), 0)
  assert.deepEqual(await ids(p), order)
  await p.mouse.move(x, y + 3)
  assert.equal(await p.locator('.dragging').count(), 1)
  const transforms = () => rows(p).evaluateAll((nodes) => nodes.slice(0, 3).map((el) => el.style.transform))
  await p.mouse.move(x, y + pitch)
  const preview = ['translateY(' + pitch + 'px)', 'translateY(-' + pitch + 'px)', '']
  // CHECK refresh-menu-drag-preview
  assert.deepEqual(await transforms(), preview)
  assert.deepEqual(await ids(p), order)
  await grip.evaluate((el) => {
    for (const event of ['pointermove', 'pointerup', 'pointercancel', 'lostpointercapture']) {
      el.dispatchEvent(new PointerEvent(event, { pointerId: window.activePointer + 10, clientY: 10 }))
    }
  })
  // CHECK refresh-menu-drag-foreign
  assert.deepEqual(await transforms(), preview)
  assert.equal(await locks(p), 3)
  await release(p)
  // CHECK refresh-menu-drag-commit
  assert.deepEqual(await ids(p), ['rename', 'pin', ...order.slice(2)])
  assert.equal(await p.getByRole('status').textContent(), '置顶会话已移至第 2 项')
  assert.ok(await focused(button(p, '排序置顶会话')))
  assert.equal(await locks(p), 0)
  assert.deepEqual(await emitted(p), [])
  await down(p)
  await release(p)
  // CHECK refresh-menu-drag-noop
  assert.deepEqual(await ids(p), ['rename', 'pin', ...order.slice(2)])
})

test('指针捕获失败、鼠标次键和非主触点不建立拖动', async (t) => {
  const p = await setup(t)
  const grip = rows(p).first().locator('.grip')
  for (const method of ['secondary', 'nonprimary', 'failed', 'thrown', 'zero']) {
    const calls = await grip.evaluate((el, method) => {
      let captures = 0
      const second = el.closest('ol').children[1]
      if (method === 'zero')
        Object.defineProperty(second, 'offsetTop', { configurable: true, value: el.closest('li').offsetTop })
      el.setPointerCapture = () => {
        captures++
        if (method === 'thrown') throw new Error('synthetic capture failure')
      }
      el.hasPointerCapture = () => false
      const event = new PointerEvent('pointerdown', {
        pointerId: 222,
        isPrimary: method !== 'nonprimary',
        button: method === 'secondary' ? 2 : 0,
        bubbles: true,
        cancelable: true,
      })
      el.dispatchEvent(event)
      delete el.setPointerCapture
      delete el.hasPointerCapture
      delete second.offsetTop
      return [captures, event.defaultPrevented]
    }, method)
    // CHECK refresh-menu-drag-invalid
    assert.deepEqual(calls, [Number(['failed', 'thrown'].includes(method)), true])
    assert.equal(await locks(p), 0)
    assert.deepEqual(await ids(p), order)
  }
})
test('常用仅剩一行时不进入拖动', async (t) => {
  const p = await setup(t, true)
  await down(p)
  // CHECK refresh-menu-drag-single
  assert.equal(await locks(p), 0)
  await release(p)
  assert.deepEqual(await ids(p), ['pin'])
})
test('压住列表底边和顶边可连续滚动，移动量包含滚动距离', async (t) => {
  const p = await setup(t)
  const body = p.locator('#app')
  const top = (await body.boundingBox()).y
  const bottom = (await p.locator('.session-menu-editor footer').boundingBox()).y
  const { x } = await down(p)
  await p.mouse.move(x, bottom + 8)
  await p.waitForFunction(() => {
    const list = document.querySelector('ol')
    const footer = document.querySelector('footer')
    return list.getBoundingClientRect().bottom <= footer.getBoundingClientRect().top + 1
  })
  // CHECK refresh-menu-drag-auto-bottom
  assert.ok(await body.evaluate((el) => el.scrollTop > 100))
  assert.deepEqual(await ids(p), order)
  await release(p)
  assert.deepEqual(await ids(p), [...order.slice(1), 'pin'])
  await down(p, 11)
  await p.mouse.move(x, top - 8)
  await p.waitForFunction(
    () =>
      document.querySelector('ol').getBoundingClientRect().top >=
      document.querySelector('#app').getBoundingClientRect().top - 1,
  )
  // CHECK refresh-menu-drag-auto-top
  assert.ok(await body.evaluate((el) => el.scrollTop < 100))
  await release(p)
  assert.deepEqual(await ids(p), order)
  assert.deepEqual(await emitted(p), [])
})

for (const method of [
  'pointercancel',
  'lostpointercapture',
  'blur',
  'visibilitychange',
  'Escape',
  'saving',
  'unmount',
]) {
  test('正在预览时 ' + method + ' 放弃位移并解除监听', async (t) => {
    const p = await setup(t)
    const { grip, x, y } = await down(p)
    await p.mouse.move(x, y + 64)
    await p.locator('.dragging').waitFor()
    await p.evaluate(() => {
      window.previousRows = [...document.querySelectorAll('ol li')]
    })
    if (method === 'saving') await patch(p, { saving: true })
    else if (method === 'Escape') await grip.press('Escape')
    else if (method === 'unmount') await p.evaluate(() => window.mountedApp.unmount())
    else
      await grip.evaluate((el, method) => {
        if (method === 'blur') window.dispatchEvent(new Event('blur'))
        else if (method === 'visibilitychange') document.dispatchEvent(new Event('visibilitychange'))
        else el.dispatchEvent(new PointerEvent(method, { pointerId: window.activePointer, bubbles: true }))
      }, method)
    await tick(p)
    const states = await p.evaluate(() =>
      window.previousRows.map((el) => [
        el.classList.contains('dragging'),
        el.style.transform,
        el.querySelector('.grip').hasPointerCapture(window.activePointer),
      ]),
    )
    // CHECK refresh-menu-drag-abort
    assert.deepEqual(
      states,
      order.map(() => [false, '', false]),
    )
    await p.mouse.up()
    assert.deepEqual(await emitted(p), [])
    if (method !== 'unmount') {
      assert.deepEqual(await ids(p), order)
      if (method === 'saving') {
        assert.equal(await locks(p), 3)
        assert.ok(await grip.isDisabled())
        await patch(p, { saving: false })
      }
      assert.equal(await locks(p), 0)
      await grip.press('Escape')
      // CHECK refresh-menu-drag-escape-cancel
      assert.deepEqual(await emitted(p), [['cancel']])
    } else assert.equal(await rows(p).count(), 0)
  })
}
