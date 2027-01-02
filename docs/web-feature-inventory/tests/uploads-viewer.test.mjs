import { test, assert, button, active, component, mount, patch } from './harness.mjs'
import { gone, phone, tick } from './workbench.mjs'

async function viewer(t, history = false, options = {}) {
  const p = await component(t, options)
  const image = await p.evaluate((history) => {
    document.getElementById('app').classList.add(history ? 'bubble' : 'composer')
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 960
    canvas.getContext('2d').fillRect(0, 0, 600, 700)
    return canvas.toDataURL('image/jpeg')
  }, history)
  await mount(p, 'AttachmentPreview.vue', { images: [image, image], files: [], disabled: true, history })
  const origin = button(p, history ? '查看会话图片 2' : '预览图片 2')
  const panel = p.getByRole('dialog', { name: history ? '会话图片预览' : '待发送图片预览', exact: true })
  const stage = panel.getByRole('region', { name: '图片查看区' })
  const photo = panel.locator('img')
  const closer = button(panel, '关闭图片预览')
  const plus = button(panel, '放大')
  const minus = button(panel, '缩小')
  const reset = button(panel, '重置缩放')
  const percent = async () => Number.parseInt(await reset.innerText(), 10)
  const enter = async (mode = 'click') => {
    if (mode === 'tap') await origin.tap()
    else if (mode === 'click') await origin.click()
    else await origin.press(mode)
    await panel.waitFor()
    await photo.evaluate((img) => img.decode())
    await tick(p)
  }
  const geom = () =>
    photo.evaluate((el) => {
      const matrix = new DOMMatrixReadOnly(getComputedStyle(el).transform)
      return [matrix.a, matrix.e, matrix.f]
    })
  return { p, panel, image, origin, stage, photo, closer, plus, minus, reset, percent, geom, enter }
}

for (const history of [false, true])
  test(
    'opening and dismissing a ' +
      (history ? 'history' : 'draft') +
      ' image restores the associated thumbnail',
    async (t) => {
      const { p, panel, origin, stage, photo, closer, enter } = await viewer(t, history)
      assert.equal(await panel.count(), 0)
      const buttons = p.locator('.attachment-controls')
      // CHECK viewer-mode
      assert.equal(await buttons.count(), history ? 0 : 2)
      if (!history) assert.ok(await button(p, '替换').first().isDisabled())
      assert.equal(await origin.locator('img').getAttribute('alt'), history ? '会话图片' : '待发送图片')
      for (const [method, dismiss] of [
        ['click', 'button'],
        ['Enter', 'Escape'],
        ['Space', 'backdrop'],
      ]) {
        await enter(method)
        await panel.getByText(history ? '图片预览' : '待发送图片 · 未上传', { exact: true }).waitFor()
        // CHECK viewer-open
        await active(closer)
        assert.equal(await photo.getAttribute('alt'), history ? '会话图片大图' : '待发送图片大图')
        assert.equal(await photo.getAttribute('draggable'), 'false')
        if (dismiss === 'button') await closer.click()
        if (dismiss === 'Escape') await p.keyboard.press('Escape')
        if (dismiss === 'backdrop') await stage.click({ position: { x: 4, y: 4 } })
        await gone(panel)
        // CHECK viewer-dismiss
        await active(origin)
      }
    },
  )

test('a crossed pointer gesture, clicking the image and tapping blank space after zoom do not dismiss', async (t) => {
  const { p, stage, photo, panel, plus, reset, enter } = await viewer(t)
  await enter()
  await photo.click()
  const box = await stage.boundingBox()
  await p.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await p.mouse.down()
  await p.mouse.move(box.x + 2, box.y + 2, { steps: 6 })
  await p.mouse.up()
  // CHECK viewer-inside
  assert.ok(await panel.isVisible())
  await plus.click()
  await stage.click({ position: { x: 3, y: 4 } })
  // CHECK viewer-zoom-blank
  assert.ok(await panel.isVisible())
  await reset.click()
  await stage.click({ position: { x: 3, y: 4 } })
  await gone(panel)
})

test('zoom buttons and reset respect the floor, 8x ceiling and rounded percent', async (t) => {
  const { plus, minus, reset, percent, geom, enter } = await viewer(t)
  await enter()
  assert.ok(await minus.isDisabled())
  const sizes = []
  for (let n = 0; n < 6; n++) {
    await plus.click()
    sizes.push(await percent())
  }
  // CHECK viewer-plus
  assert.deepEqual(sizes, [150, 225, 338, 506, 759, 800])
  assert.ok(await plus.isDisabled())
  await minus.click()
  // CHECK viewer-minus
  assert.equal(await percent(), 533)
  await reset.click()
  // CHECK viewer-reset
  assert.deepEqual(await geom(), [1, 0, 0])
  assert.ok(await minus.isDisabled())
  await plus.click()
  await minus.click()
  assert.equal(await percent(), 100)
})

test('pixel, line and page wheels preserve an off-centre point, clamp scale, and block background scrolling', async (t) => {
  const { p, stage, panel, reset, geom, enter } = await viewer(t)
  await enter()
  const send = (mode, delta) =>
    stage.evaluate(
      (el, [deltaMode, deltaY]) => {
        const box = el.getBoundingClientRect()
        const e = new WheelEvent('wheel', {
          deltaMode,
          deltaY,
          bubbles: true,
          cancelable: true,
          clientX: box.x + box.width / 2 + 30,
          clientY: box.y + box.height / 2 - 20,
        })
        return !el.dispatchEvent(e)
      },
      [mode, delta],
    )
  const suppressed = await panel
    .locator('header')
    .evaluate(
      (el) => !el.dispatchEvent(new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: 1 })),
    )
  // CHECK viewer-scroll
  assert.ok(suppressed)
  for (const [mode, unit] of [
    [0, 1],
    [1, 16],
    [2, await stage.evaluate((el) => el.clientHeight)],
  ]) {
    assert.ok(await send(mode, -500 / unit))
    const [scale, x, y] = await geom()
    // CHECK viewer-wheel
    assert.ok(Math.abs(scale - Math.E) < 0.001)
    assert.ok(Math.abs(x + 30 * (scale - 1)) < 1 && Math.abs(y - 20 * (scale - 1)) < 1)
    await reset.click()
  }
  await send(0, -3000)
  assert.equal((await geom())[0], 8)
  await send(0, 3000)
  await tick(p)
  // CHECK viewer-wheel-down
  assert.deepEqual(await geom(), [1, 0, 0])
})

test('touch, pointer lifetimes, midpoint motion, edge clamping, third touch and lost capture', async (t) => {
  const { p, panel, stage, photo, geom, reset, plus, enter } = await viewer(t, false, phone)
  await enter('tap')
  // CHECK viewer-touch
  assert.ok(await panel.isVisible())
  const offsets = await stage.evaluate((el) => {
    const box = el.getBoundingClientRect()
    const tracked = []
    el.setPointerCapture = (id) => tracked.push(id)
    window.pointer = (kind, id, x, y, button = 0) =>
      el.dispatchEvent(
        new PointerEvent(kind, {
          pointerId: id,
          pointerType: 'touch',
          bubbles: true,
          cancelable: true,
          button,
          clientX: box.x + box.width / 2 + x,
          clientY: box.y + box.height / 2 + y,
        }),
      )
    window.pointer('pointerdown', 8, 0, 0, 1)
    window.pointer('pointerdown', 1, 0, -50)
    window.pointer('pointerdown', 2, 0, 50)
    window.pointer('pointerdown', 3, 0, 0)
    window.pointer('pointermove', 3, 200, 20)
    return tracked
  })
  // CHECK viewer-pointer-gate
  assert.deepEqual(offsets, [1, 2])
  assert.deepEqual(await geom(), [1, 0, 0])
  const move = (kind, id, x = 0, y = 0) => p.evaluate((args) => window.pointer(...args), [kind, id, x, y])
  await move('pointermove', 1, 0, -150)
  await move('pointermove', 2, 0, 150)
  // CHECK viewer-pinch-open
  assert.equal((await geom())[0], 3)
  await move('pointermove', 1, 30, -120)
  await move('pointermove', 2, 30, 120)
  const [scale, x] = await geom()
  // CHECK viewer-pinch-close
  assert.ok(Math.abs(scale - 2.4) < 0.01 && x > 0)
  await move('pointerup', 2)
  await move('pointermove', 1, 16000, 15000)
  const [, dx, dy] = await geom()
  const stageBox = await stage.boundingBox()
  const imageBox = await photo.boundingBox()
  // CHECK viewer-pan
  assert.ok(Math.abs(dx - (imageBox.width - stageBox.width) / 2) < 1)
  assert.ok(Math.abs(dy - (imageBox.height - stageBox.height) / 2) < 1)
  for (const kind of ['pointerup', 'pointercancel', 'lostpointercapture']) {
    await reset.tap()
    await plus.tap()
    await move('pointerdown', 1)
    await move(kind, 1)
    await move('pointermove', 1, 20, 30)
    // CHECK viewer-pointer-end
    assert.deepEqual(await geom(), [1.5, 0, 0])
  }
  await reset.tap()
  await stage.tap({ position: { x: 8, y: 10 } })
  await gone(panel)
})

test('viewport changes recenter and release active gestures, replacement arrays close a stale preview', async (t) => {
  const { p, image, panel, origin, stage, photo, plus, geom, enter } = await viewer(t, true, phone)
  await enter('tap')
  await plus.tap()
  await p.setViewportSize({ width: 812, height: 375 })
  await p.waitForFunction(
    () => document.querySelector('.image-viewer .percent')?.textContent.trim() === '100%',
  )
  // CHECK viewer-rotate
  assert.deepEqual(await geom(), [1, 0, 0])
  const box = await stage.boundingBox()
  const displayed = await photo.boundingBox()
  assert.ok(displayed.width <= box.width && displayed.height <= box.height)
  await patch(p, { images: [image, image] })
  await gone(panel)
  // CHECK viewer-replaced
  await active(origin)
  await enter('tap')
  await patch(p, { images: [] })
  await gone(panel)
  assert.equal(await origin.count(), 0)
})
