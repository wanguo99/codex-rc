import assert from 'node:assert/strict'

// A saturated long draft must not temporarily shrink the visible composer
// while measuring its content. The forced layout at scrollHeight is where
// the transcript viewport used to expand and clamp its scroll position.
export async function assertStableLongDraft(targetPage, paneSelector) {
  const editor = targetPage.getByLabel('会话消息输入', { exact: true })
  const original = await editor.inputValue()
  await editor.fill('Long draft fixture. '.repeat(180))
  await targetPage.waitForFunction(() => {
    const input = document.querySelector('[aria-label="会话消息输入"]')
    return input && input.scrollHeight > input.clientHeight && input.clientHeight >= 100
  })
  const geometry = await targetPage.evaluate(async (selector) => {
    const editor = document.querySelector('[aria-label="会话消息输入"]')
    const pane = document.querySelector(selector)
    const frame = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))
    await frame()
    const before = { height: pane.clientHeight, top: pane.scrollTop, editor: editor.clientHeight }
    const readings = []
    const descriptor = Object.getOwnPropertyDescriptor(Element.prototype, 'scrollHeight')
    Object.defineProperty(Element.prototype, 'scrollHeight', {
      ...descriptor,
      get() {
        if (this === editor)
          readings.push({ height: pane.clientHeight, top: pane.scrollTop, editor: editor.clientHeight })
        return descriptor.get.call(this)
      },
    })
    const heights = []
    const observer = new MutationObserver((records) => {
      for (const record of records) heights.push(record.oldValue)
    })
    observer.observe(editor, { attributes: true, attributeFilter: ['style'], attributeOldValue: true })
    const frames = []
    try {
      for (let i = 0; i < 8; i++) {
        editor.value += 'x'
        editor.dispatchEvent(new Event('input', { bubbles: true }))
        await frame()
        frames.push({ height: pane.clientHeight, top: pane.scrollTop, editor: editor.clientHeight })
      }
    } finally {
      observer.disconnect()
      Object.defineProperty(Element.prototype, 'scrollHeight', descriptor)
    }
    return { before, readings, heights, frames }
  }, paneSelector)
  assert.ok(
    geometry.readings.every(
      (sample) => sample.editor === geometry.before.editor && sample.height === geometry.before.height,
    ),
    'Long draft measurement changed visible layout: ' + JSON.stringify(geometry),
  )
  assert.equal(geometry.heights.length, 0, 'Saturated draft must not rewrite textarea height')
  assert.ok(
    geometry.frames.every(
      (sample) =>
        Math.abs(sample.height - geometry.before.height) <= 1 &&
        Math.abs(sample.top - geometry.before.top) <= 1,
    ),
    'Typing must preserve transcript geometry and scroll position: ' + JSON.stringify(geometry),
  )
  await editor.fill(original)
  if (original.length < 30)
    await targetPage.waitForFunction(
      () => document.querySelector('[aria-label="会话消息输入"]')?.clientHeight < 100,
    )
}
