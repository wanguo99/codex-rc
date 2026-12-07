import assert from 'node:assert/strict'

// The account badge has independent connection semantics, not session-work colors.
export async function assertAccountConnection(page, state) {
  const dot = page.locator(`.account-connection-dot[data-state="${state}"]`)
  await dot.waitFor()
  const colors = await dot.evaluate((element) => {
    const root = document.documentElement
    const previous = root.dataset.theme
    try {
      return ['dark', 'light'].map((theme) => {
        root.dataset.theme = theme
        return getComputedStyle(element).backgroundColor
      })
    } finally {
      if (previous === undefined) delete root.dataset.theme
      else root.dataset.theme = previous
    }
  })
  assert.deepEqual(
    colors,
    {
      online: ['rgb(86, 255, 173)', 'rgb(36, 135, 84)'],
      reconnecting: ['rgb(255, 211, 92)', 'rgb(165, 119, 6)'],
      offline: ['rgb(145, 160, 170)', 'rgb(134, 165, 181)'],
    }[state],
  )
}
