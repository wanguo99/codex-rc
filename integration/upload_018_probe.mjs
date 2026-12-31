// Additional observations for the stock FE11 upload fixture. Never retain text,
// file paths, operation IDs or the contents of an exception.
export function watchAttachments(page, report) {
  const start = performance.now()
  const state = (report.attachment = { selected: [], requested: 0, chosen: 0, errors: [], layout: [] })
  page.on('filechooser', () => state.chosen++)
  page.on('pageerror', (error) => {
    const kind = /ResizeObserver/i.test(error.message)
      ? 'resize'
      : /Load failed|NetworkError|Failed to fetch/i.test(error.message)
        ? 'load'
        : 'other'
    state.errors.push({
      ms: Math.floor(performance.now() - start),
      after: report.checks.length,
      afterImage: report.checks.some((c) => c.id === 'W16-092.png'),
      kind,
    })
  })
  return state
}

export async function measure(page, state) {
  state.layout.push(
    await page.evaluate(async () => {
      await document.fonts.ready
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
      const root = document.documentElement
      const control = document.querySelector('.attachment-upload-toggle')?.getBoundingClientRect()
      return {
        width: innerWidth,
        height: innerHeight,
        overflow: root.scrollWidth - root.clientWidth,
        onScreen:
          !!control &&
          control.width > 0 &&
          control.height > 0 &&
          control.left >= 0 &&
          control.right <= innerWidth &&
          control.top >= 0 &&
          control.bottom <= innerHeight,
      }
    }),
  )
}
