import assert from 'node:assert/strict'
import { createServer } from 'vite'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { launchFixtureBrowser, engine } from './fixture-browser.mjs'

const repositoryRoot = fileURLToPath(new URL('../', import.meta.url))
const root = process.env.RC_POPUP_SOURCE || repositoryRoot
const measureOnly = process.env.RC_POPUP_MEASURE_ONLY === '1'
const server = await createServer({ root, server: { host: '127.0.0.1', port: 0 }, logLevel: 'error' })
await server.listen()
const origin = server.resolvedUrls.local[0]
const browser = await launchFixtureBrowser()
try {
  const palettes = process.env.RC_COMPARE_THEME ? ['before-theme', 'current'] : ['current']
  for (const palette of palettes) {
    const page = await browser.newPage({ viewport: { width: 390, height: 720 } })
    await page.goto(origin + 'tests/fixtures/interaction-performance.html')
    await page.waitForFunction(() => !!window.fixture)
    if (palette === 'before-theme') {
      const historical = ['style.css', 'theme.css', 'workspace-ui.css']
        .map((name) =>
          execFileSync('git', ['show', 'ca45f3f^:frontend/src/' + name], {
            cwd: repositoryRoot,
            encoding: 'utf8',
          }),
        )
        .join('\n')
      await page.evaluate((css) => {
        for (const node of document.querySelectorAll('style[data-vite-dev-id]')) {
          if (/\/src\/(style|theme|workspace-ui)\.css$/.test(node.getAttribute('data-vite-dev-id')))
            node.remove()
        }
        const style = document.createElement('style')
        style.textContent = css
        document.head.append(style)
      }, historical)
    }
    await page.evaluate(() => {
      window.geometryReads = 0
      for (const key of ['getClientRects', 'getBoundingClientRect']) {
        const original = Element.prototype[key]
        Element.prototype[key] = function (...args) {
          if (this.matches('.composer-input, .modal-scrim, .rail-drawer')) window.geometryReads++
          return original.apply(this, args)
        }
      }
    })
    const cdp = engine === 'chromium' ? await page.context().newCDPSession(page) : null
    if (cdp) {
      await cdp.send('Performance.enable')
      if (process.env.RC_POPUP_CPU_RATE)
        await cdp.send('Emulation.setCPUThrottlingRate', { rate: Number(process.env.RC_POPUP_CPU_RATE) })
    }
    const metrics = async () => {
      if (!cdp) return null
      const { metrics } = await cdp.send('Performance.getMetrics')
      const values = Object.fromEntries(metrics.map((x) => [x.name, x.value]))
      assert.ok(Number.isFinite(values.LayoutDuration) && Number.isFinite(values.LayoutCount))
      return values
    }
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
    const before = await metrics()
    const openMs = await page.evaluate(async () => {
      const start = performance.now()
      window.fixture.start()
      while (
        document.querySelectorAll(
          '.interaction-window-stack :is(.interaction-dock, .interaction-stack-preview)',
        ).length !== 3
      ) {
        if (performance.now() - start > 10000) throw new Error('Fixture did not open three requests')
        await new Promise((r) => requestAnimationFrame(r))
      }
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
      return performance.now() - start
    })
    const opened = await metrics()
    const promote = async (title) => {
      const preview = page.locator('.interaction-stack-preview').filter({ hasText: title })
      if (await preview.count()) await preview.click()
    }
    const compact = page.locator('.interaction-stack-preview')
    const openInput = page.getByRole('button', { name: '输入', exact: true })
    if (
      (await compact.count()) &&
      (await page.locator('.interaction-window-stack .interaction-banner').count())
    )
      assert.equal(await page.locator('.interaction-window-stack .request-card').count(), 0)
    const showInput = async () => {
      if (await openInput.isVisible()) await openInput.click()
    }
    await promote('fixture question')
    const draft = page.getByRole('textbox', { name: 'fixture：其他操作或答案' })
    await showInput()
    await draft.fill('synthetic draft')
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
    const geometryBeforeBurst = await page.evaluate(() => window.geometryReads)
    const frames = await page.evaluate(async () => {
      const durations = []
      let last = performance.now()
      for (let i = 0; i < 30; i++) {
        window.fixture.tick()
        await new Promise((r) => requestAnimationFrame(r))
        const now = performance.now()
        durations.push(now - last)
        last = now
      }
      return { p95: durations.sort((a, b) => a - b)[28], max: Math.max(...durations) }
    })
    const after = await metrics()
    const report = await page.evaluate(() => ({
      geometryReads: window.geometryReads,
      payloadChars: [...document.querySelectorAll('.request-code')].reduce(
        (n, el) => n + el.textContent.length,
        0,
      ),
      reads: window.fixture.count.reads,
      responses: window.fixture.count.responses,
      fullTexts: document.querySelectorAll('.request-code-long').length,
      shadow: getComputedStyle(document.querySelector('.interaction-dock')).boxShadow,
      backdrop: getComputedStyle(document.querySelector('.interaction-dock')).backdropFilter,
    }))
    assert.equal(await draft.inputValue(), 'synthetic draft')
    assert.equal(report.responses, 0)
    if (!measureOnly) {
      assert.equal(report.fullTexts, 0, 'Long texts must remain unmounted until expanded')
      assert.equal(report.payloadChars, 0, 'Approval bodies must not be mounted at first')
      assert.ok(
        report.geometryReads - geometryBeforeBurst <= 4,
        'Unrelated revisions must not remeasure composer geometry',
      )
      assert.ok(report.reads <= 6, 'Revision burst must remain coalesced')
      assert.equal(await draft.evaluate((node) => node === document.activeElement), true)

      // Complete context remains accessible, not truncated or replaced in the
      // request used for response validation. Opening a huge text preserves lines.
      await promote('fixture command')
      const showApproval = page
        .locator('.interaction-banner-actions')
        .getByRole('button', { name: '查看详情' })
      if (await showApproval.isVisible()) await showApproval.click()
      const command = page
        .locator('.request-card')
        .filter({ hasText: 'fixture command' })
        .locator('.request-approval-details')
      if (!(await command.evaluate((element) => element.open))) await command.locator('summary').click()
      const full = command.locator('.request-code-long')
      await full.waitFor()
      assert.equal(await full.textContent(), await page.evaluate(() => window.fixture.payload))
      assert.equal(await full.evaluate((node) => getComputedStyle(node).whiteSpace), 'pre')
      await command.locator('summary').click()
      await full.waitFor({ state: 'detached' })
      await promote('fixture files')
      if (await showApproval.isVisible()) await showApproval.click()
      const files = page
        .locator('.request-card')
        .filter({ hasText: 'fixture files' })
        .locator('.request-approval-details')
      if (!(await files.evaluate((element) => element.open))) await files.locator('summary').click()
      const diffText = files.getByLabel('Diff完整内容', { exact: true })
      await diffText.waitFor()
      assert.equal(
        await diffText.textContent(),
        await page.evaluate(() => 'fixture diff\n' + window.fixture.payload.slice(0, 140000)),
      )
      assert.equal(
        await files.getByLabel('文件变更完整内容', { exact: true }).textContent(),
        await page.evaluate(() => window.fixture.payload.slice(0, 90000)),
      )
      await files.locator('summary').click()
      await diffText.waitFor({ state: 'detached' })
      await promote('fixture question')
      await showInput()
      await page.evaluate(() => window.fixture.setWaiting(true))
      await draft.waitFor()
      await page.waitForFunction(
        () => document.querySelector('input[aria-label="fixture：其他操作或答案"]').disabled,
      )
      assert.equal(await draft.inputValue(), 'synthetic draft')
      await page.evaluate(() => window.fixture.setWaiting(false))
      await page.waitForFunction(
        () => !document.querySelector('input[aria-label="fixture：其他操作或答案"]').disabled,
      )
      assert.equal(await draft.inputValue(), 'synthetic draft')
      if (await page.locator('.interaction-stack-preview').count()) {
        for (const title of ['fixture command', 'fixture files']) {
          await promote(title)
          await page.getByRole('button', { name: '关闭待处理交互', exact: true }).click()
        }
        await page.locator('.interaction-stack-preview').first().waitFor({ state: 'detached' })
        if (await openInput.isVisible()) assert.equal(await draft.count(), 0)
        await showInput()
        await draft.waitFor()
        assert.equal(await draft.inputValue(), 'synthetic draft')
      }
      assert.equal(await page.evaluate(() => window.fixture.count.responses), 0)
    }
    console.log(
      JSON.stringify({
        palette,
        engine,
        openMs: Math.round(openMs),
        frames,
        ...report,
        burstGeometryReads: report.geometryReads - geometryBeforeBurst,
        layoutOpenMs: cdp ? Math.round((opened.LayoutDuration - before.LayoutDuration) * 1000) : null,
        layoutBurstMs: cdp ? Math.round((after.LayoutDuration - opened.LayoutDuration) * 1000) : null,
        layoutCount: cdp ? after.LayoutCount - before.LayoutCount : null,
      }),
    )
    await page.close()
  }
  if (!measureOnly) {
    const single = await browser.newPage({ viewport: { width: 390, height: 720 } })
    await single.goto(origin + 'tests/fixtures/interaction-performance.html?single=1')
    await single.waitForFunction(() => !!window.fixture)
    await single.evaluate(() => window.fixture.start())
    const button = single
      .locator('.interaction-banner-actions')
      .getByRole('button', { name: '查看详情', exact: true })
    await button.waitFor()
    assert.equal(await single.locator('.request-full-body').count(), 0)
    await button.click()
    const text = single.getByLabel('命令完整内容', { exact: true })
    await text.waitFor()
    assert.equal(await text.textContent(), await single.evaluate(() => window.fixture.payload))
    assert.equal(await single.evaluate(() => window.fixture.count.responses), 0)
    await single.close()
    const page = await browser.newPage({ viewport: { width: 390, height: 720 } })
    await page.goto(origin + 'tests/fixtures/interaction-performance.html?inline=1')
    await page.waitForFunction(() => !!window.fixture)
    await page.evaluate(() => window.fixture.start())
    const draft = page.getByRole('textbox', { name: 'fixture：其他操作或答案' })
    await draft.waitFor()
    const details = page.locator('.request-approval-details')
    await details.waitFor()
    assert.equal(
      await details.locator('.request-full-body').count(),
      0,
      'Short approval body must also be lazy',
    )
    await details.getByText('查看详情', { exact: true }).click()
    const full = details.getByLabel('命令完整内容', { exact: true })
    await full.waitFor()
    assert.equal(await full.textContent(), await page.evaluate(() => window.fixture.shortCommand))
    await details.getByText('收起详情', { exact: true }).click()
    await full.waitFor({ state: 'detached' })
    await draft.fill('inline draft')
    const before = await page.evaluate(() => window.fixture.count.reads)
    await page.evaluate(async () => {
      for (let i = 0; i < 30; i++) {
        window.fixture.tick()
        await new Promise((r) => requestAnimationFrame(r))
      }
    })
    const reads = await page.evaluate(() => window.fixture.count.reads)
    assert.ok(reads - before <= 2, 'Inline revision burst must stay coalesced')
    assert.equal(await draft.inputValue(), 'inline draft')
    assert.equal(await draft.evaluate((node) => node === document.activeElement), true)
    await page.evaluate(() => window.fixture.setWaiting(true))
    await page.waitForFunction(
      () => document.querySelector('input[aria-label="fixture：其他操作或答案"]').disabled,
    )
    assert.equal(await draft.inputValue(), 'inline draft')
    await page.evaluate(() => window.fixture.setWaiting(false))
    await page.waitForFunction(
      () => !document.querySelector('input[aria-label="fixture：其他操作或答案"]').disabled,
    )
    assert.equal(await draft.inputValue(), 'inline draft')
    assert.equal(await page.evaluate(() => window.fixture.count.responses), 0)
    console.log(
      JSON.stringify({
        engine,
        inlineBurstReads: reads - before,
        inlineShortApprovalLazy: true,
        inlineDraftPreserved: true,
      }),
    )
    await page.close()
  }
} finally {
  await browser.close()
  await server.close()
}
