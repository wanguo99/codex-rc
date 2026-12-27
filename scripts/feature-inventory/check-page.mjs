// Local report only. The browser is never pointed at the RC service.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { createRequire } from 'node:module'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const require = createRequire(new URL('../../frontend/package.json', import.meta.url))
const engines = require('playwright')
const here = new URL('../../docs/feature-inventory/', import.meta.url)
const url = new URL('index.html', here).href
const python = process.env.PYTHON || 'python3'
const comparison = JSON.parse(readFileSync(new URL('comparison/stats.json', here), 'utf8'))
const reviewCsv = 'comparison/recommendations.csv'

async function download(page, domain = '', table = 'features.csv') {
  const wait = page.waitForEvent('download')
  await page.click('#export')
  const file = await wait
  // Use an independent CSV parser for BOM, quoting, every field and pagination.
  execFileSync(python, [
    '-I',
    '-B',
    '-c',
    String.raw`
import csv, sys
from pathlib import Path
def rows(file):
    assert Path(file).read_bytes()[:3] == b"\xef\xbb\xbf"
    with open(file, encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f, strict=True))
actual, expected = map(rows,sys.argv[1:3])
prefix = sys.argv[3]
filtered = [expected[0]]+[x for x in expected[1:] if x[0].startswith(prefix)]
assert len(actual) == len(filtered), (len(actual),len(filtered))
for i,(a,b) in enumerate(zip(actual,filtered)):
    assert a == b, (i,[n for n,(x,y) in enumerate(zip(a,b)) if x!=y])
`,
    await file.path(),
    fileURLToPath(new URL(table, here)),
    domain,
  ])
  await file.delete()
}

async function accessibility(page, label) {
  await page.evaluate(require('axe-core').source)
  const result = await page.evaluate(async () => {
    const audit = await window.axe.run(document, {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] },
    })
    return [audit.violations.map((x) => [x.id, x.nodes[0].target]), audit.incomplete.map((x) => x.id)]
  })
  assert.deepEqual(result[0], [], label)
  if (result[1].length) console.log(label, 'manual review', result[1])
}

async function exercise(name, width, colorScheme) {
  const browser = await engines[name].launch()
  try {
    const page = await browser.newPage({
      viewport: { width, height: 900 },
      colorScheme,
      acceptDownloads: true,
    })
    page.setDefaultTimeout(10000)
    const errors = []
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('request', (request) => {
      const target = new URL(request.url())
      if (!['file:', 'blob:', 'data:'].includes(target.protocol)) errors.push(target.protocol)
    })
    await page.route(/^https?:/u, (route) => route.abort())
    await page.goto(url + '#features')
    const stats = await page.evaluate(
      () => JSON.parse(document.querySelector('#inventory').textContent).stats,
    )
    async function count(n) {
      await page.waitForFunction(
        (num) => Number(document.querySelector('#summary b')?.textContent.replaceAll(',', '')) === num,
        n,
      )
      assert.equal(await page.locator('#export').isEnabled(), n > 0)
    }
    async function fits(view) {
      const actual = await page.evaluate(() => document.documentElement.scrollWidth)
      assert.equal(actual, width, name + ' ' + view + ' overflow')
    }
    async function openFirst(label) {
      const first = page.locator('#content details').first()
      if (!(await first.evaluate((element) => element.open))) await first.locator('summary').first().click()
      await page.waitForSelector('details[open] .card-body > *')
      await fits(label)
    }
    await count(stats.features)
    await fits('features')
    if (name === 'chromium') {
      await accessibility(page, 'features')
      await download(page)
    }
    const categories = stats.upgrade.categories
    await page.click('#lede a[href="#features?delta=新增"]')
    await count(categories['新增'])
    if (await page.isVisible('#select-domain')) await page.selectOption('#select-domain', 'F13')
    else await page.click('#domains [data-val="F13"]')
    await count(1)
    await openFirst('declared image format')
    assert.match(await page.innerText('details[open]'), /F13-029/)
    await page.click('#clear')
    await count(stats.features)
    await page.fill('#q', 'F24-161')
    await count(1)
    await openFirst('predecessor index')
    assert.match(await page.innerText('details[open]'), /主线隔离验证 · STAMP/)
    assert.match(await page.innerText('details[open]'), /8 种异常均被拒绝/)
    await page.getByRole('link', { name: '查看 STAMP 验证批次' }).click()
    await page.waitForFunction(() => document.querySelector('#q').value === 'STAMP')
    await count(1)
    await openFirst('predecessor check')
    assert.match(await page.innerText('details[open]'), /probe_predecessor\.py/)
    await page.goto(url + '#features')
    await count(stats.features)
    await page.selectOption('#select-delta', 'Rust 判定变化')
    await count(categories['Rust 判定变化'])
    await openFirst('status changes')
    assert.match(await page.innerText('details[open]'), /部分实现 → 未实现/)
    assert.match(await page.innerText('details[open]'), /Rust 隔离探针 · ORDER/)
    assert.match(await page.innerText('details[open]'), /单目标、双目标.*Rust 返回 HTTP 405/)
    await page.reload()
    await count(categories['Rust 判定变化'])
    await page.selectOption('#select-delta', '未变')
    await count(stats.upgrade.unchanged)
    await page.click('#clear')
    await page.fill('#q', 'F21-001')
    await count(1)
    await openFirst('stock appearance regression')
    assert.match(await page.innerText('details[open]'), /Rust 隔离探针 · APPEAR/)
    assert.match(await page.innerText('details[open]'), /theme 单项提交通过主线模型校验，Rust 返回 HTTP 422/)
    await page.click('#clear')
    await count(stats.features)
    await page.locator('#pagination button').nth(2).click()
    assert.match(page.url(), /n=2/)
    await page.reload()
    await page.locator('#pagination button').first().click()
    assert.ok(!page.url().includes('n=2'))
    if (await page.isVisible('#select-domain')) await page.selectOption('#select-domain', 'F12')
    else await page.click('#domains [data-val="F12"]')
    await count(stats.domain.F12.all)
    await openFirst('F12')
    await download(page, 'F12')
    assert.equal(await page.locator('details[open]').count(), 1)
    await page.click('#clear')
    await page.selectOption('#select-status', '部分实现')
    await count(stats.status['部分实现'])
    await page.click('#clear')
    await page.selectOption('#select-source', 'rust')
    await page.selectOption('#select-grade', '仅间接关联')
    await count(stats.test.rust['仅间接关联'])
    await page.click('#clear')
    await page.fill('#q', 'F12-003 跟随当前轮次连续发送')
    await count(1)
    assert.match(await page.innerText('details[open] .card-body'), /rust\/src\//i)
    await page.fill('#q', 'f12-003')
    await page.waitForFunction(
      () => location.hash.toLowerCase().includes('q=f12-003') && !location.hash.includes('+'),
    )
    await count(1)
    await page.fill('#q', 'no_matching_item_xyz')
    await count(0)
    await page.locator('#q').press('Escape')
    await count(stats.features)
    await page.goto(url + '#F15-036')
    await count(1)
    await page
      .locator('details[open] .card-body')
      .getByText('仅覆盖无绑定', { exact: false })
      .first()
      .waitFor()
    await fits('evidence limits')
    if (name === 'chromium') await accessibility(page, 'F15-036')
    assert.equal(await page.locator('details[open] .comparison').count(), 1)
    await page.click('#nav [data-page=review]')
    await count(comparison.features)
    await fits('review')
    if (name === 'chromium') {
      await download(page, '', reviewCsv)
      await accessibility(page, 'review')
    }
    await page.selectOption('#select-project', 'gateway')
    await count(comparison.projects.gateway.features)
    await page.reload()
    await count(comparison.projects.gateway.features)
    assert.equal(await page.inputValue('#select-project'), 'gateway')
    const actionCount = async (key) =>
      Number(
        (await page.innerText(`#highlights [data-key=action][data-val="${key}"] .stat`)).replaceAll(',', ''),
      )
    assert.equal(await actionCount(''), comparison.projects.gateway.features)
    const adjusted = await actionCount('调整')
    assert.ok(adjusted > 0 && adjusted < comparison.actions['调整'])
    await fits('project example')
    if (name === 'chromium') await accessibility(page, 'project example')
    await page.click('#highlights .example a')
    await count(1)
    assert.equal(new URL(page.url()).hash, '#F08-001')
    await page.goBack()
    await count(comparison.projects.gateway.features)
    await page.click('#highlights [data-key=action][data-val="调整"]')
    await count(adjusted)
    assert.equal(await actionCount(''), comparison.projects.gateway.features)
    await page.click('#clear')
    await page.click('#highlights [data-key=action][data-val="调整"]')
    await count(comparison.actions['调整'])
    await page.selectOption('#select-status', '已实现')
    await count(comparison.byStatus['已实现']['调整'])
    await page.click('#clear')
    await page.selectOption('#select-relation', '独立')
    await count(comparison.relations['独立'])
    await openFirst('independent assessment')
    assert.equal(await page.locator('details[open] .peer-source').count(), 0)
    await page.click('#clear')
    await page.selectOption('#select-focus', '2')
    await count(3)
    assert.match(await page.innerText('#highlights .topic'), /终端刚开启的轮次/)
    await page.fill('#q', 'F12-001')
    await count(1)
    assert.equal(await actionCount('调整'), 1)
    assert.equal(await actionCount('保留'), 0)
    await download(page, 'F12-001', reviewCsv)
    const reference = page.locator('details[open] .peer-source[href*="turn_start.rs#L752-L771"]')
    const { repo, sha } = comparison.projects.codex
    assert.equal(
      await reference.getAttribute('href'),
      `https://github.com/${repo}/blob/${sha}/codex-rs/app-server/tests/suite/v2/turn_start.rs#L752-L771`,
    )
    assert.equal(await reference.getAttribute('target'), '_blank')
    assert.equal(await reference.getAttribute('referrerpolicy'), 'no-referrer')
    assert.equal(await reference.getAttribute('rel'), 'noopener noreferrer')
    await fits('review detail')
    if (name === 'chromium') await accessibility(page, 'review detail')
    await page.goto(url + '#review?project=codex&q=F19-030')
    await page
      .locator('details[open] .comparison')
      .getByText(/ordinaryUsageAllowed/)
      .first()
      .waitFor()
    await count(1)
    await page.selectOption('#select-relation', '独立')
    await count(0)
    await page.click('#nav [data-page=gaps]')
    await count(stats.gaps)
    await page.click('[data-key=priority][data-val=P0]')
    await count(
      Object.values(stats.domain)
        .filter((d) => d.priority === 'P0')
        .reduce((sum, d) => sum + d.gaps, 0),
    )
    await openFirst('P0')
    const totals = await page.evaluate(() =>
      Object.fromEntries(
        Object.entries(JSON.parse(document.querySelector('#inventory').textContent).tables).map(([k, v]) => [
          k,
          v.rows.length,
        ]),
      ),
    )
    for (const [view, tabs] of Object.entries({
      files: ['files', 'commits', 'changes', 'delta', 'support'],
      api: ['http', 'ws', 'native', 'public', 'db'],
      evidence: ['runs', 'checks', 'pending', 'tests'],
    })) {
      await page.click(`#nav [data-page="${view}"]`)
      for (const [i, tab] of tabs.entries()) {
        if (i) await page.click(`[data-key=tab][data-val="${tab}"]`)
        await count(totals[tab])
        await openFirst(tab)
        if (name === 'chromium' && view === 'files' && tab !== 'files') {
          const stem = 'updates/' + stats.main.slice(0, 8)
          const report = {
            commits: stem + '-commits.csv',
            changes: stem + '-files.csv',
            delta: stem + '-features.csv',
            support: 'support-files.csv',
          }
          await download(page, '', report[tab])
          await accessibility(page, tab)
        }
        if (tab === 'changes') {
          await page.selectOption('#select-kind', '新增')
          await count(stats.upgrade.files['新增'])
        }
        if (tab === 'delta') {
          await page.selectOption('#select-kind', 'Rust 判定变化')
          await count(categories['Rust 判定变化'])
        }
        if (tab === 'http') {
          await page.selectOption('#select-sub', '明确拒绝')
          await count(stats.http['明确拒绝'])
          await page.selectOption('#select-sub', '未注册')
          await count(stats.http['未注册'])
          assert.ok((await page.locator('main').innerText()).includes('/api/v2/session-order'))
        }
      }
    }
    await page.click('#nav [data-page=api]')
    await page.locator('details summary').first().click()
    await page.locator('details[open] button[data-id]').first().click()
    await count(1)
    assert.match(page.url(), /#F\d\d-\d{3,}$/)
    assert.deepEqual(errors, [])
    console.log(
      name,
      width,
      colorScheme,
      'PASS file URL, filters, deltas, evidence, navigation, 14 tables, comparisons, pinned sources, CSV and no external requests',
    )
  } finally {
    await browser.close()
  }
}
const pick = process.argv.slice(2)
const matrix = [
  ['chromium', 1440, 'light'],
  ['webkit', 390, 'dark'],
  ['firefox', 320, 'light'],
]
for (const engine of pick)
  assert.ok(
    matrix.some(([name]) => name === engine),
    engine,
  )
for (const setup of matrix) if (!pick.length || pick.includes(setup[0])) await exercise(...setup)
