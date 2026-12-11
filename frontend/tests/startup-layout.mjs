import assert from 'node:assert/strict'

// Called with application assets or API responses still held by a fixture.
// Measure the three visible elements, not just the document background.
export async function assertStartupLayout(page) {
  const shell = page.locator('[data-codex-startup]')
  await shell.waitFor()
  // Streaming HTML parsing can attach an element just before its text arrives.
  for (const tag of ['strong', 'p', 'a']) await shell.locator(':scope > ' + tag).waitFor()
  const layout = await shell.evaluate((node) => {
    const rects = [...node.querySelectorAll(':scope > strong, :scope > p, :scope > a')].map((element) => {
      const { x, y, width, height } = element.getBoundingClientRect()
      return { x, y, width, height }
    })
    return {
      rects,
      viewport: { width: window.innerWidth, height: window.innerHeight },
      shellBackground: getComputedStyle(node).backgroundColor,
      bodyBackground: getComputedStyle(document.body).backgroundColor,
    }
  })
  const { rects, viewport } = layout
  assert.equal(rects.length, 3, 'Startup keeps its brand, status and recovery link')
  assert.ok(rects.every(({ width, height }) => width > 0 && height > 0))
  assert.ok(rects.every(({ x, width }) => Math.abs(x + width / 2 - viewport.width / 2) <= 2))
  assert.ok(
    Math.abs((rects[0].y + rects[2].y + rects[2].height) / 2 - viewport.height / 2) <= 2,
    'Startup content is vertically centered before the full application CSS loads',
  )
  assert.equal(layout.shellBackground, layout.bodyBackground)
  return rects.map((rect) => Object.values(rect).map(Math.round))
}
