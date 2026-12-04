// The parent owns a temporary loopback service and injects synthetic native events through a pipe.
import assert from 'node:assert/strict'
import { createInterface } from 'node:readline'
import { engine, launchFixtureBrowser } from './fixture-browser.mjs'

const lines = createInterface({ input: process.stdin })[Symbol.asyncIterator]()
async function read() {
  const line = await lines.next()
  assert.ok(!line.done)
  return JSON.parse(line.value)
}
const config = await read()
assert.equal(new URL(config.origin).hostname, '127.0.0.1')
const browser = await launchFixtureBrowser()
try {
  for (let n = 0; n < config.samples; n++) {
    const context = await browser.newContext({
      ignoreHTTPSErrors: true,
      serviceWorkers: 'block',
      viewport: { width: 1280, height: 800 },
    })
    try {
      await context.addCookies([
        { name: config.cookieName, value: config.cookie, url: config.origin, secure: true, httpOnly: true },
      ])
      const page = await context.newPage()
      await page.goto(config.origin, { waitUntil: 'commit' })
      const slowReady = config.slowTargetMs
        ? page.waitForFunction(
            () => {
              if (
                [...document.querySelectorAll('.thread-row')].some((el) =>
                  el.textContent.includes('synthetic-target-0-1'),
                )
              )
                return performance.now()
            },
            null,
            { timeout: 20000 },
          )
        : null
      const catalog = await page.waitForFunction(
        () => {
          const row = [...document.querySelectorAll('.thread-row')].find(
            (el) =>
              el.textContent.includes('synthetic-target-0-0') &&
              el.getBoundingClientRect().height &&
              el.getBoundingClientRect().bottom > 0 &&
              el.getBoundingClientRect().top < window.innerHeight,
          )
          if (row) return performance.now()
        },
        null,
        { timeout: 20000 },
      )
      process.stdout.write(JSON.stringify({ inject: n }) + '\n')
      const { injectedAt } = await read()
      const banner = await page.waitForFunction(
        () => {
          const el = document.querySelector('.interaction-banner-main')
          if (el?.getBoundingClientRect().height) return performance.timeOrigin + performance.now()
        },
        null,
        { timeout: 20000 },
      )
      const approvalMs = (await banner.jsonValue()) - injectedAt
      assert.ok(approvalMs >= 0)
      process.stdout.write(
        JSON.stringify({
          catalogMs: await catalog.jsonValue(),
          slowReadyMs: slowReady ? await (await slowReady).jsonValue() : null,
          approvalMs,
          engine,
        }) + '\n',
      )
      await read()
    } finally {
      await context.close()
    }
  }
} finally {
  await browser.close()
  process.stdin.destroy()
}
