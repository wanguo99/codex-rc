// Offline inventory self-check. Never start the workbench or any network fixture.
import assert from 'node:assert/strict'
import { execFileSync, spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const [area, ...requested] = process.argv.slice(2)
assert(area, 'Provide the snapshot directory used by setup')
const engines = requested.length ? requested : ['chromium']
const playwright = createRequire(resolve(area, 'run/frontend/package.json'))('playwright')
const entries = readFileSync(join(here, '../entries.jsonl'), 'utf8').trimEnd().split('\n').map(JSON.parse)
const updates = new Map(
  readFileSync(join(here, '../changes.jsonl'), 'utf8')
    .trimEnd()
    .split('\n')
    .map(JSON.parse)
    .map((row) => [row.id, row.kind]),
)
const evidence = readFileSync(join(here, '../test-evidence.jsonl'), 'utf8')
  .trimEnd()
  .split('\n')
  .map(JSON.parse)
const count = (n) =>
  '匹配 ' + n.toLocaleString('zh-CN') + ' / ' + entries.length.toLocaleString('zh-CN') + ' 条'
const args = ['-B', join(here, 'browse.py'), '--output']

async function exercise(file, engine) {
  assert(['chromium', 'webkit', 'firefox'].includes(engine))
  const browser = await playwright[engine].launch()
  try {
    const p = await browser.newPage({ offline: true, viewport: { width: 1280, height: 840 } })
    const failures = []
    p.setDefaultTimeout(5000)
    p.on('pageerror', (e) => failures.push(String(e)))
    p.on('request', (r) => {
      if (!r.url().startsWith('file:')) failures.push(r.url())
    })
    const url = pathToFileURL(file).href
    await p.goto(url)
    const find = p.locator('#search')
    const results = p.locator('#matches')
    const current = p.locator('.id a')
    const checkCount = async (n) => assert.equal(await results.textContent(), count(n))
    const size = async (width, height) => {
      await p.setViewportSize({ width, height })
      const overflow = await p.evaluate(() =>
        [...document.querySelectorAll('body,header,form,#list,article')]
          .filter((node) => node.scrollWidth > node.clientWidth + 1)
          .map((node) => node.id || node.nodeName),
      )
      assert.deepEqual(overflow, [])
    }
    const fold = async (key, pattern) => {
      const summary = p.locator('summary').filter({ hasText: key })
      await summary.click()
      assert.match(await summary.locator('..').innerText(), pattern)
    }
    await checkCount(entries.length)
    assert.equal(await p.locator('#domain option').count(), 25)
    assert.equal(await current.innerText(), entries[0].id)
    assert.equal(await p.locator('#before').isDisabled(), true)
    await p.locator('#after').click()
    assert.equal(await current.innerText(), entries[40].id)
    await p.locator('#before').click()
    assert.equal(await current.innerText(), entries[0].id)
    await p.locator('#domain').selectOption('W17')
    await checkCount(entries.filter((e) => e.id.startsWith('W17-')).length)
    await find.fill('w17-025 enter')
    await checkCount(1)
    assert.equal(await p.locator('h1').innerText(), '普通回车发起新任务')
    await fold('H096', /server\/controls.py:618-633/)
    const example = entries.find((e) => e.id === 'W17-025').verification
    const direct = evidence.find(
      (v) =>
        example.tests.includes(v.id) &&
        v.source.includes('delivery-keys.test.mjs') &&
        Object.values(v.runs).some((run) => run[1].length),
    )
    const py = evidence.find(
      (v) =>
        example.python.includes(v.id) &&
        v.case.endsWith('test_explicit_control_scoped_resume_message_and_interrupt'),
    )
    await fold(direct.id, /同步断言/)
    await fold(py.id, /test_explicit_control_scoped_resume_message_and_interrupt/)
    await find.fill('W18-945')
    await checkCount(0)
    assert.equal(await p.locator('h1').innerText(), '没有匹配的入口')
    assert.equal(await p.locator('#after').isDisabled(), true)
    await p.locator('#clear-filters').click()
    await checkCount(entries.length)
    for (const [kind, condition] of [
      ['direct', (e) => e.transport.length],
      ['upstream', (e) => !e.transport.length && e.requires.length],
      ['other', (e) => !e.transport.length && !e.requires.length],
    ]) {
      await p.locator('#kind').selectOption(kind)
      await checkCount(entries.filter(condition).length)
    }
    await p.locator('#clear-filters').click()
    for (const level of ['断言通过', '驱动通过', 'special']) {
      await p.locator('#level').selectOption(level)
      await checkCount(
        entries.filter((e) => (level === 'special' ? e.boundary : e.verification.status === level)).length,
      )
    }
    await p.locator('#clear-filters').click()
    for (const kind of ['new', 'revised', 'refs', 'same']) {
      await p.locator('#change').selectOption(kind)
      await checkCount(entries.filter((e) => (updates.get(e.id) || 'same') === kind).length)
    }
    await p.locator('#change').selectOption('revised')
    await find.fill('W09-060')
    await checkCount(1)
    await fold('427337c0', /仅未加载行/)
    await p.locator('#clear-filters').click()
    await p.locator('#change').selectOption('new')
    await find.fill('W09-199 H114')
    await checkCount(1)
    await fold('H114', /session_order.py/)
    await find.fill('W09-199 改动=session_order.py')
    await checkCount(1)
    await fold('改动行', /H114 · backend\/codex_rc\/server\/session_order\.py/)
    await find.fill('W07-324 改动=SessionMenuEditor')
    await checkCount(1)
    await fold('改动行', /W07-324 · frontend\/src\/workspace\/SessionMenuEditor\.vue/)
    await find.fill('W07-324 改动=missing.vue')
    await checkCount(0)
    await p.locator('#clear-filters').click()
    await find.fill('W09-099 改动=SessionManagement.vue')
    await checkCount(1)
    await fold('改动行', /上版行号/)
    await p.locator('#clear-filters').click()
    await find.fill('W07-052 tapWorkspace @click')
    await checkCount(1)
    assert.equal(await current.textContent(), 'W07-052')
    await find.fill('W07-425 tapWorkspace')
    await p.locator('#level').selectOption('special')
    await checkCount(1)
    assert.equal(await current.textContent(), 'W07-425')
    await find.fill('W07-052 tapWorkspace')
    await checkCount(0)
    await p.locator('#clear-filters').click()
    await find.fill('H053')
    await checkCount(
      entries.filter((e) => [...e.transport, ...e.requires, ...e.examples].includes('H053')).length,
    )
    const relation = p.locator('#kind')
    await find.fill('h114')
    await checkCount(46)
    await relation.selectOption('direct')
    await checkCount(38)
    await find.fill('W09-252 H114')
    await checkCount(0)
    await relation.selectOption('upstream')
    await checkCount(1)
    await find.fill('改动=session_order.py h114')
    await checkCount(8)
    await relation.selectOption('other')
    await checkCount(0)
    await find.fill('H037')
    await checkCount(3)
    await find.fill('H083')
    await checkCount(1)
    assert.equal(await current.textContent(), 'W10-230')
    await p.locator('#clear-filters').click()
    await find.fill('W17-025 server/controls.py:618')
    await checkCount(1)
    await find.fill('AccountProfile @keydown.esc.stop')
    await checkCount(1)
    assert.equal(await current.textContent(), 'W03-080')
    await fold('@keydown.esc.stop', /keydown.escape · extra/)
    await size(972, 780)
    await size(740, 360)
    await size(320, 640)
    await find.fill('W18-945')
    await p.locator('.item').click()
    assert.equal(await p.locator('#list').isVisible(), false)
    assert.equal(await current.innerText(), 'W18-945')
    await p.emulateMedia({ colorScheme: 'dark' })
    await size(360, 720)
    await p.keyboard.press('Escape')
    assert.equal(await p.locator('.item').isVisible(), true)
    assert.equal(await p.locator('article').isVisible(), false)
    await p.locator('.item').click()
    await p.locator('#back').click()
    assert.equal(await find.inputValue(), 'W18-945')
    await p.goto(url + '#' + entries.at(-1).id)
    await p.waitForFunction((id) => document.querySelector('.id a')?.textContent === id, entries.at(-1).id)
    await p.locator('#back').click()
    assert.equal(await p.locator('#after').isDisabled(), true)
    await p.goto(url + '#absent')
    await p.waitForFunction((id) => document.querySelector('.id a')?.textContent === id, entries[0].id)
    await checkCount(entries.length)
    if (engine === 'chromium') {
      // Exercise every data row, including all references to Python, channels and test drivers.
      const seen = await p.evaluate(() => {
        const ids = []
        const advance = document.getElementById('after')
        while (true) {
          for (const item of document.querySelectorAll('.item')) {
            item.click()
            const detail = document.getElementById('content')
            if (
              detail.querySelector('.id code')?.textContent !== item.dataset.id ||
              !detail.querySelector('h1')?.textContent ||
              detail.querySelectorAll('.group').length !== 3 ||
              detail.textContent.includes('[object Object]')
            )
              throw Error(item.dataset.id)
            ids.push(item.dataset.id)
          }
          if (advance.disabled) break
          advance.click()
        }
        return ids
      })
      assert.deepEqual(
        seen,
        entries.map((e) => e.id),
      )
    }
    assert.deepEqual(failures, [])
    console.log(
      engine + ' offline checks passed' + (engine === 'chromium' ? ' · ' + entries.length + ' details' : ''),
    )
  } finally {
    await browser.close()
  }
}
const tmp = mkdtempSync(join(tmpdir(), 'web-reader-'))
try {
  const file = join(tmp, 'inventory.html')
  execFileSync('python3', [...args, file])
  const previous = readFileSync(file)
  assert.equal(spawnSync('python3', [...args, file]).status, 2)
  assert.deepEqual(readFileSync(file), previous)
  for (const engine of engines) await exercise(file, engine)
} finally {
  rmSync(tmp, { recursive: true, force: true })
}
