// W18-584/590 with a visible editor and no software keyboard. Derive the
// expectation from the test viewport, independently of the rendered CSS.
export function interactionLayout(width, height, hasTouch) {
  const mobile = width <= 760 || (hasTouch && width <= 1024 && height <= 600 && width > height)
  const lift = mobile ? Math.max(0, Math.min(56, (height - 400) / 5)) : 0
  return { mobile, lift }
}

export async function waitForInteractionAnchor(page, expectedLift) {
  await page.waitForFunction(
    (lift) => {
      const stack = document.querySelector('.interaction-window-stack')?.getBoundingClientRect()
      const editor = document.querySelector('.composer .composer-input')?.getBoundingClientRect()
      return stack && editor && Math.abs(editor.top - stack.bottom - 8 - lift) < 2
    },
    expectedLift,
    { timeout: 4000 },
  )
}
