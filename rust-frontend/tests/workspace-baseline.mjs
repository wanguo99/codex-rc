// Synthetic UI samples only. The report deliberately contains no request bodies,
// user content, device keys, full URLs, or host-specific paths.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises'
import { basename, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { engine } from './fixture-browser.mjs'
import { withWorkspaceFixture } from './workspace/fixture.mjs'
import { loginWorkspace } from './workspace/login.mjs'

const root = fileURLToPath(new URL('../../', import.meta.url))
const dist = fileURLToPath(new URL('../dist/', import.meta.url))
const local = join(root, '.local')
await mkdir(local, { recursive: true, mode: 0o700 })
const directory = await mkdtemp(join(local, 'frontend-baseline-' + engine + '-'))
console.log('Report: .local/' + basename(directory))
const hash = (bytes) => createHash('sha256').update(bytes).digest('hex')
const entry = () => readFile(join(dist, 'index.html')).then(hash)
const report = { engine, html: await entry(), clock: '2026-12-27T17:45:00Z', samples: [] }
const contracts = await readFile(join(root, 'docs/product-inventory/contracts/web.jsonl'), 'utf8')
const routes = contracts
  .trim()
  .split('\n')
  .map(JSON.parse)
  .filter(({ id }) => id.startsWith('H'))
  .flatMap(({ id, transport }) =>
    transport.map((path) => ({
      id,
      pattern: new RegExp('^' + path.replace(/\{[^}]+\}/g, '[^/]+') + '$'),
      literals: path.split('/').filter((piece) => !piece.startsWith('{')).length,
    })),
  )
  .sort((a, b) => b.literals - a.literals)

const profiles = [
  [
    'desktop',
    false,
    [
      [1280, 800],
      [1920, 1080],
      [761, 840],
      [760, 840],
    ],
  ],
  [
    'touch',
    true,
    [
      [390, 844],
      [320, 680],
      [375, 812],
      [430, 932],
      [844, 390],
      [844, 300],
      [768, 1024],
      [1024, 768],
    ],
  ],
]
for (const [name, hasTouch, dimensions] of profiles) {
  const [width, height] = dimensions[0]
  await withWorkspaceFixture(
    async (fixture) => {
      const { page, origin, sessionRow } = fixture
      report.browser = page.context().browser().version()
      const cdp = engine === 'chromium' && (await page.context().newCDPSession(page))
      let requests = []
      page.on('request', (request) => {
        const url = new URL(request.url())
        if (url.origin !== origin || !url.pathname.startsWith('/api/v2/')) return
        const key = request.method() + ' ' + url.pathname
        requests.push(routes.find((route) => route.pattern.test(key))?.id ?? 'unmapped')
      })
      const capture = async (screen) => {
        const viewport = page.viewportSize()
        const filename = [name, screen, viewport.width, viewport.height].join('-') + '.png'
        // A retained hover after rotating WebKit can otherwise highlight a
        // different control in each shot. Leave touch activation unchanged.
        await page.mouse.move(viewport.width - 1, 1)
        if (screen === 'chat') {
          await page.getByRole('region', { name: '待处理交互', exact: true }).waitFor()
          // Wait for the ResizeObserver to fit the card above this editor.
          // Record a failure if the anchor never converges after a resize.
          await page.waitForFunction(
            () => {
              const stack = document.querySelector('.interaction-window-stack')?.getBoundingClientRect()
              const editor = document.querySelector('.composer .composer-input')?.getBoundingClientRect()
              return stack && editor && Math.abs(editor.top - stack.bottom - 8) < 2
            },
            undefined,
            { timeout: 4000 },
          )
        }
        await page.evaluate(async () => {
          await document.fonts.ready
          await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
        })
        const png = await page.screenshot({
          animations: 'disabled',
          caret: 'hide',
          path: join(directory, filename),
        })
        const stats = await page.evaluate(() => ({
          elements: document.querySelectorAll('*').length,
          rows: document.querySelectorAll('.thread-row').length,
          messages: document.querySelectorAll('.message').length,
          overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
          assets: [
            ...new Set(
              performance
                .getEntriesByType('resource')
                .map(({ name }) => new URL(name).pathname)
                .filter((path) => /^\/assets\/[^/]+\.(js|css)$/.test(path)),
            ),
          ].sort(),
        }))
        const heapBytes = cdp ? (await cdp.send('Runtime.getHeapUsage')).usedSize : null
        const sample = {
          filename,
          hasTouch,
          viewport,
          screen,
          ...stats,
          heapBytes,
          requests,
          sha256: hash(png),
        }
        report.samples.push(sample)
        await writeFile(join(directory, 'report.json'), JSON.stringify(report, null, 2) + '\n')
        console.log(
          filename,
          stats.elements,
          stats.rows,
          stats.messages,
          stats.overflow,
          requests.length,
          heapBytes,
        )
        requests = []
        assert.equal(stats.overflow, 0, 'Unexpected page-level overflow in ' + filename)
        assert.ok(stats.assets.length, 'No resource timing entries for ' + filename)
        assert.ok(!sample.requests.includes('unmapped'), 'Missing H mapping in ' + filename)
      }
      // The wide status bar displays remaining quota time. Use one instant
      // for screenshots while retaining real timers and animation frames.
      // Playwright's clock also replaces PerformanceResourceTiming. Keep the
      // resource map and elapsed measurements in the original browser.
      await page.addInitScript((instant) => {
        window.Date = new Proxy(Date, {
          construct: (target, args) => Reflect.construct(target, args.length ? args : [instant]),
        })
      }, report.clock)
      await page.goto(origin)
      await page.getByRole('heading', { name: '登录工作台' }).waitFor()
      await capture('login')
      await loginWorkspace(fixture)
      await capture('list')
      const row = sessionRow('项目 A').locator('.thread-row')
      if (hasTouch) await row.tap()
      else await row.click()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      for (const [width, height] of dimensions) {
        await page.setViewportSize({ width, height })
        await page.locator('main.chat').waitFor()
        await capture('chat')
      }
      // A pending request covers much of a short landscape display. Keep both
      // views so a regression in either the card or the transcript is visible.
      const banner = page.getByRole('region', { name: '待处理交互', exact: true })
      await banner.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
      await banner.waitFor({ state: 'detached' })
      await page.setViewportSize(hasTouch ? { width: 844, height: 300 } : { width, height })
      await capture('uncovered')
      await page.setViewportSize({ width: 1280, height: 800 })
      await page.locator('.rail-footer .rail-theme-picker select').selectOption('dark')
      await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
      await page.setViewportSize({ width, height })
      await capture('dark')
      assert.equal(fixture.interactionWrites.length, 0)
      assert.equal(fixture.commandWrites.length, 0)
      if (cdp) await cdp.detach()
    },
    { assets: dist, viewport: { width, height }, hasTouch },
  )
}
assert.equal(await entry(), report.html, 'Build changed during capture')
report.complete = true
await writeFile(join(directory, 'report.json'), JSON.stringify(report, null, 2) + '\n')
