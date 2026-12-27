// Capability check for an unchanged native drag, in a blank document without app CSS.
// A successful control drag means the application must satisfy the original assertion.
export async function nativeResize(page) {
  const control = await page.context().newPage()
  try {
    await control.setContent('<textarea style="resize:vertical;width:220px;height:90px">sample</textarea>')
    const input = control.locator('textarea')
    for (const offset of [5, 2, 9, 12]) {
      const { x, y, width, height } = await input.boundingBox()
      await control.mouse.move(x + width - offset, y + height - offset)
      await control.mouse.down()
      await control.mouse.move(x + width + 30, y + height + 140, { steps: 7 })
      await control.mouse.up()
      await control.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => resolve())))
      if ((await input.boundingBox()).height !== height) return true
    }
    return false
  } finally {
    await control.close()
  }
}
