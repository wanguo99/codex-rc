import { withWorkspaceFixture, loginWorkspace } from './harness.mjs'
export const phone = { hasTouch: true, viewport: { width: 390, height: 820 } }
export const gone = (locator) => locator.waitFor({ state: 'hidden' })
export const tick = (page) =>
  page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  )
export const workbench = (run, options = {}, before, login = {}) =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    page.setDefaultTimeout(5000)
    ctx.updateAttention(false, undefined, false)
    await before?.(ctx)
    await loginWorkspace(ctx, login)
    const open = async (title = '项目 A') => {
      await sessionRow(title).locator('.thread-row').click()
      await page.locator('.chat-heading').getByText(title, { exact: true }).waitFor()
    }
    await run({
      ...ctx,
      open,
      input: page.getByLabel('会话消息输入', { exact: true }),
      chat: page.locator('.chat .transcript'),
    })
  }, options)

export const swipe = (target, x, dx, dy = 0, finish = 'touchend', ms = 120) =>
  target.evaluate(
    (el, args) => {
      const [x, dx, dy, finish, ms] = args
      const emit = (type, at) => {
        const event = new Event(type, { bubbles: true, cancelable: true })
        const points = [{ identifier: 8, clientX: x + at * dx, clientY: 180 + at * dy }]
        Object.defineProperties(event, {
          touches: { value: type === 'touchend' ? [] : points },
          changedTouches: { value: points },
          timeStamp: { value: 5 + ms * at },
        })
        el.dispatchEvent(event)
      }
      emit('touchstart', 0)
      emit('touchmove', 0.5)
      if (finish !== 'hold') emit(finish, 1)
    },
    [x, dx, dy, finish, ms],
  )
