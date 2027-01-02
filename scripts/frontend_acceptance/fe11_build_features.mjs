// Verify the frozen build and the installed Vite plugins. Only mutate a scratch copy.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { cp, mkdir, mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { gzipSync } from 'node:zlib'
import '../../frontend/tests/build-contracts.mjs'
import { loadGroups } from '../../frontend/scripts/build-dependencies.mjs'
import config from '../../frontend/vite.config.ts'

const front = new URL('../../frontend/', import.meta.url)
const require = createRequire(new URL('package.json', front))
const graph = '.vite/budget-graph.json'

test('F24-098 the budget accepts the full candidate and rejects oversized or stale compressed assets', async (t) => {
  const work = await mkdtemp(join(tmpdir(), 'fe11-budget-'))
  t.after(() => rm(work, { recursive: true, force: true }))
  for (const path of ['dist', graph, 'scripts/check-build-budget.mjs', 'scripts/build-dependencies.mjs']) {
    await mkdir(dirname(join(work, path)), { recursive: true })
    await cp(new URL(path, front), join(work, path), { recursive: true })
  }
  const check = () =>
    spawnSync(process.execPath, ['scripts/check-build-budget.mjs'], { cwd: work, encoding: 'utf8' })
  const valid = check()
  assert.equal(valid.status, 0, valid.stderr)
  const marker = 'PASS all clean-build size budgets'
  assert.ok(valid.stdout.trimEnd().endsWith(marker))
  const values = JSON.parse(valid.stdout.slice(0, valid.stdout.lastIndexOf(marker)))
  assert.equal(values.planControlsRaw.max, 11_000)
  assert.equal(values.planControls.max, 5_250)
  const boot = join(work, 'dist/assets/boot.js')
  const before = await readFile(boot)
  await writeFile(boot, Buffer.alloc(507_001))
  const huge = check()
  assert.equal(huge.status, 1)
  assert.match(huge.stderr, /boot\.js exceeds .*raw JS chunk budget/)
  assert.equal(huge.stdout.includes(marker), false)
  await writeFile(boot, before)
  await writeFile(boot + '.gz', gzipSync('unrelated'))
  const stale = check()
  assert.equal(stale.status, 1)
  assert.match(stale.stderr, /AssertionError.*boot\.js\.gz/)
  assert.equal(stale.stdout.includes(marker), false)
})

test('F24-135 shared factory initializes independent JavaScript and TypeScript grammars and rejects drift', async () => {
  const plugin = config.plugins.find((p) => p.name === 'codex-rc-share-javascript-grammar')
  assert.equal(plugin.apply, 'build')
  const language = join(dirname(require.resolve('highlight.js/package.json')), 'es', 'languages')
  const ts = join(language, 'typescript.js')
  const js = join(language, 'javascript.js')
  const source = await readFile(ts, 'utf8')
  const loader = {
    error(message) {
      throw new Error(message)
    },
  }
  const transformed = await plugin.transform.call(loader, source, ts)
  const redirected = await plugin.transform.call(loader, await readFile(js, 'utf8'), js)
  assert.match(redirected, /export \{ javascript as default \} from ['"]\.\/typescript\.js['"]/)
  const shared = await import('data:text/javascript;base64,' + Buffer.from(transformed).toString('base64'))
  const core = require('highlight.js/lib/core')
  const actual = core.newInstance()
  const expected = core.newInstance()
  for (const [name, factory] of [
    ['javascript', shared.javascript],
    ['typescript', shared.default],
  ]) {
    actual.registerLanguage(name, factory)
    expected.registerLanguage(name, require('highlight.js/lib/languages/' + name))
  }
  assert.notEqual(actual.getLanguage('javascript'), actual.getLanguage('typescript'))
  const code = 'interface Shape { key: string }\nconst text = "test"'
  const markup = (library, language) => library.highlight(code, { language }).value
  for (const lang of ['javascript', 'typescript']) assert.equal(markup(actual, lang), markup(expected, lang))
  assert.notEqual(markup(actual, 'javascript'), markup(actual, 'typescript'))
  await assert.rejects(
    plugin.transform.call(loader, '// changed factory\n' + source, ts),
    /Review the shared JavaScript grammar/,
  )
})

test('F24-138 the login and initial workspace graph do not contain terminal emulator code', async () => {
  const chunks = JSON.parse(await readFile(new URL(graph, front), 'utf8'))
  const names = await readdir(fileURLToPath(new URL('dist/assets/', front)))
  const built = new Map(names.filter((n) => /\.(js|css)$/.test(n)).map((n) => ['assets/' + n, {}]))
  const { collect, login, incremental } = loadGroups(chunks, built)
  const emulator = collect(['SshTerminal'])
  assert.ok(emulator.size > 0)
  assert.ok(emulator.isDisjointFrom(login))
  assert.ok(emulator.isDisjointFrom(incremental))
})
