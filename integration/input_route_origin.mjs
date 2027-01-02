// Observe only synthetic H086/H067 of the second Python input. Never inspect headers or bodies.
import assert from 'node:assert/strict'
export function watch(context, origin, base, delayControl) {
  const mark = (event) => console.log('EVENT', event)
  if (!delayControl) {
    mark('prefix')
    return
  }
  mark('delayed')
  const [target, thread] = base.split('/threads/')
  assert.ok(thread)
  const operations = origin + target + '/operations?' + new URLSearchParams({ threadId: thread })
  const control = origin + base + '/control'
  const disabled = Promise.withResolvers()
  const entered = Promise.withResolvers()
  let armed = false
  let held
  let matched
  const route = context.route.bind(context)
  context.route = (pattern, guard) =>
    route(pattern, async (current) => {
      const req = current.request()
      if (!armed || held || req.url() !== operations || req.method() !== 'GET') return guard(current)
      held = req
      mark('H067-held')
      entered.resolve()
      await disabled.promise
      mark('H067-continue')
      try {
        await guard(current)
        mark('H067-continued')
      } catch (error) {
        if (error.message === 'route.continue: Route is already handled!') mark('H067-already-handled')
        throw error
      }
    })
  context.on('response', (res) => {
    if (res.request() === held || res.request() === matched) {
      assert.equal(res.status(), 200)
      mark(res.request() === held ? 'H067-200' : 'H086-200')
    }
  })
  context.once('page', (page) => {
    // Pin the Playwright core. Call through with the original arguments and preserve failures.
    const disable = page._disableInterception.bind(page)
    page._disableInterception = async (...args) => {
      if (!armed) return disable(...args)
      mark('H086-expiring')
      await disable(...args)
      armed = false
      mark('H086-expired')
      disabled.resolve()
    }
    const original = page.route.bind(page)
    page.route = async (pattern, handler, options) => {
      if (options?.times !== 1) {
        mark('H101-installed')
        return original(pattern, handler, options)
      }
      assert.ok(!armed)
      armed = true
      mark('H086-installed')
      return original(
        pattern,
        async (current) => {
          matched = current.request()
          assert.equal(matched.method(), 'GET')
          assert.ok(matched.url() === control)
          mark('H086-entered')
          await entered.promise
          await handler(current)
          mark('H086-returned')
        },
        options,
      )
    }
  })
}
