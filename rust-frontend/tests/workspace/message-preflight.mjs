// The background refresh reads the same control URL as a send. Change the
// fixture only while the composer is submitting its first message.
export async function onNextMessagePreflight(page, handle) {
  const control = '**/targets/east/threads/shared/control'
  const sending = page.locator('button.send[aria-busy=true]')
  let pending
  async function intercept(route) {
    if (route.request().method() !== 'GET' || !(await sending.count())) return route.fallback()
    // A cancelled refresh can still reach this handler after the tap. Until
    // the peer update has been released, no overlapping control read may
    // bypass that gate and deliver the replacement mode prematurely.
    if (pending) {
      await pending
      return route.fallback()
    }
    pending = handle(route)
    try {
      await pending
    } finally {
      await page.unroute(control, intercept)
    }
  }
  await page.route(control, intercept)
}
