// Deterministic INT-046 reproduction, entirely on ephemeral loopback. The only
// input is the path to Playwright installed from the pinned frontend lock.
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { restricted } from './preview_pair.mjs'

const require = createRequire(import.meta.url)
const { chromium } = require(resolve(process.argv[2], 'playwright'))
const server = createServer((req, res) => {
  res.end(req.url === '/' ? '<html></html>' : '{"manageable":true}')
})
await new Promise((ready) => server.listen(0, '127.0.0.1', ready))
const origin = 'http://127.0.0.1:' + server.address().port
const url = origin + '/targets'

async function attempt(browser, drain) {
  const context = await browser.newContext()
  try {
    await context.route('**/*', (r) => r.continue())
    const page = await context.newPage()
    await page.goto(origin)
    const entered = Promise.withResolvers()
    const release = Promise.withResolvers()
    const done = Promise.withResolvers()
    const gate = async (route) => {
      try {
        const response = await route.fetch({ maxRedirects: 0 })
        entered.resolve()
        await release.promise
        await route.fulfill({ response, json: { manageable: false } })
        done.resolve('delivered')
      } catch (error) {
        if (drain || !/Route is already handled/i.test(error.message)) throw error
        done.resolve('alreadyHandled')
      }
    }
    let network
    const issue = async () => {
      network = page.evaluate(async (u) => (await (await fetch(u)).json()).manageable, url)
      await entered.promise
    }
    if (drain) {
      const exiting = restricted(page, url, gate, issue)
      await entered.promise
      // The response stays pending until this specific callback may fulfill it.
      release.resolve()
      await exiting
    } else {
      await page.route(url, gate)
      await issue()
      await page.unroute(url, gate)
      release.resolve()
    }
    const result = { drain, manageable: await network, state: await done.promise }
    assert.equal(result.manageable, !drain)
    assert.equal(result.state, drain ? 'delivered' : 'alreadyHandled')
    console.log(JSON.stringify(result))
  } finally {
    await context.close()
  }
}

let browser
try {
  browser = await chromium.launch()
  await attempt(browser, false)
  await attempt(browser, true)
} finally {
  await browser?.close()
  server.close()
}
