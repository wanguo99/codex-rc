import assert from 'node:assert/strict'
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { fileURLToPath, pathToFileURL } from 'node:url'
import katex from 'katex'
import { build, normalizePath } from 'vite'
import config from '../vite.config.ts'

// Capture the arguments before any Unicode alias can be overwritten. Always
// compare to the installed library and expose internal tables only in tests.
function instrument(source) {
  const registration = 'function defineSymbol(mode, font, group, replace, name, acceptUnicodeChar) {'
  assert.ok(source.includes(registration))
  return (
    'export const registrations = []\n' +
    source.replace(registration, registration + 'registrations.push([...arguments]);') +
    '\nexport { symbols, fontMetricsData }'
  )
}

function aliases(table) {
  const entries = Object.values(table)
  return entries.map((entry) => entries.indexOf(entry))
}

test('production KaTeX keeps every glyph, symbol registration and rendered result', async (t) => {
  const root = await mkdtemp(join(tmpdir(), 'rc-math-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  const entry = fileURLToPath(import.meta.resolve('katex'))
  const source = await readFile(entry, 'utf8')
  const original = JSON.parse(source.match(/var fontMetricsData = (\{[\s\S]*?\n\});/)[1])
  const plugin = config.plugins.find((item) => item.name === 'codex-rc-compact-metrics')
  assert.ok(plugin)
  for (const result of [null, { id: 'renamed/katex.mjs' }])
    await assert.rejects(
      plugin.buildStart.call({
        resolve: async () => result,
        error: (message) => {
          throw new Error(message)
        },
      }),
      /Expected the installed KaTeX module/,
    )
  const originalModule = join(root, 'original.mjs')
  await writeFile(originalModule, instrument(source))
  const stock = await import(pathToFileURL(originalModule))
  assert.throws(() => plugin.transform('', normalizePath(entry)), /Review KaTeX symbol/)
  assert.throws(
    () => plugin.transform(source.replace('var version =', 'var changed ='), normalizePath(entry)),
    /Review KaTeX symbol/,
  )
  assert.throws(
    () => plugin.transform(source.replace('\ndefineSymbol(', '\nupgraded('), normalizePath(entry)),
    /Review KaTeX symbol/,
  )
  // Build the real lazy entry so the property sharing pass runs on the same
  // application chunk. Expose the installed library's tables only in this test.
  const renderer = fileURLToPath(new URL('../src/mathRenderer.ts', import.meta.url))
  await build({
    configFile: false,
    cacheDir: join(root, 'cache'),
    publicDir: false,
    logLevel: 'silent',
    plugins: [
      plugin,
      config.plugins.find((item) => item.name === 'codex-rc-share-property-keys'),
      {
        name: 'inspect-glyph-table',
        transform(code, id) {
          if (id === normalizePath(renderer)) return code + "\nexport * from 'katex'"
          if (id !== normalizePath(entry)) return
          assert.match(code, /function rcGlyph\(/)
          assert.match(code, /function rcSymbols\(/)
          return instrument(code)
        },
      },
    ],
    build: {
      outDir: join(root, 'out'),
      minify: config.build.minify,
      terserOptions: config.build.terserOptions,
      rollupOptions: {
        input: renderer,
        preserveEntrySignatures: 'strict',
        output: { entryFileNames: 'metrics.mjs' },
      },
    },
  })
  const compact = await import(pathToFileURL(join(root, 'out', 'metrics.mjs')))
  assert.deepEqual(compact.fontMetricsData, original)
  assert.ok(stock.registrations.length > 600)
  assert.deepEqual(compact.registrations, stock.registrations)
  assert.deepEqual(compact.symbols, stock.symbols)
  for (const mode of ['math', 'text']) {
    assert.deepEqual(Object.keys(compact.symbols[mode]), Object.keys(stock.symbols[mode]))
    assert.deepEqual(aliases(compact.symbols[mode]), aliases(stock.symbols[mode]))
  }
  const glyphs = Object.values(compact.fontMetricsData).flatMap(Object.values)
  assert.ok(glyphs.length > 0)
  assert.equal(new Set(glyphs).size, glyphs.length)
  for (const displayMode of [false, true]) {
    const options = {
      displayMode,
      throwOnError: true,
      trust: false,
      strict: 'error',
      maxSize: 10,
      maxExpand: 500,
      output: 'htmlAndMathml',
    }
    for (const formula of [
      'E=mc^2',
      String.raw`\int_0^1 x^2\,\mathrm{d}x`,
      String.raw`\frac{\sqrt{2}}{\alpha}`,
      String.raw`\sum_{i=1}^n a_i`,
      String.raw`\mathbb{R}^n`,
      String.raw`\left(\begin{matrix}1 & 2 \\ 3 & 4\end{matrix}\right)`,
      String.raw`\uparrow \downarrow`,
      String.raw`\LaTeX`,
    ])
      assert.equal(compact.renderToString(formula, options), katex.renderToString(formula, options))
  }
})

test('math CSS references every original WOFF2 face without embedding unused glyphs', async () => {
  const sheet = new URL('katex.min.css', import.meta.resolve('katex'))
  const css = await readFile(sheet, 'utf8')
  const names = [...css.matchAll(/url\(fonts\/(KaTeX_[\w-]+\.woff2)\)/g)].map((match) => match[1])
  assert.ok(names.includes('KaTeX_Size3-Regular.woff2'))
  const plugin = config.plugins.find((item) => item.name === 'codex-rc-math-fonts')
  assert.ok(plugin)
  const { assetsInlineLimit } = config.build
  assert.equal(assetsInlineLimit('unrelated.woff2'), undefined)
  assert.equal(assetsInlineLimit('thumbnail.png'), undefined)
  const { output } = await build({
    configFile: false,
    publicDir: false,
    logLevel: 'silent',
    plugins: [plugin],
    build: {
      write: false,
      assetsInlineLimit,
      rollupOptions: { input: fileURLToPath(sheet) },
    },
  })
  const stylesheet = output.find((item) => item.fileName.endsWith('.css'))
  assert.ok(stylesheet)
  const faces = output.filter((item) => item.fileName.endsWith('.woff2'))
  assert.equal(faces.length, names.length)
  for (const name of names) {
    const prefix = 'assets/' + name.slice(0, -6) + '-'
    const asset = faces.find((item) => item.fileName.startsWith(prefix))
    assert.ok(asset, name)
    assert.ok(stylesheet.source.includes('/' + asset.fileName), name)
    const original = await readFile(new URL('fonts/' + name, sheet))
    assert.deepEqual(Buffer.from(asset.source), original, name)
  }
})

test('production size selectors expand back to the exact ordered KaTeX rules', async () => {
  const sheet = new URL('katex.min.css', import.meta.resolve('katex'))
  const css = await readFile(sheet, 'utf8')
  const plugin = config.plugins.find((item) => item.name === 'codex-rc-math-fonts')
  const id = normalizePath(fileURLToPath(sheet))
  const rules = css.match(/\.katex \.fontsize-ensurer\.reset-size\d+\.size\d+,[^{}]*\{[^{}]*\}/g)
  assert.equal(rules.length, 11 * 11)
  const source = rules.join('')
  const result = plugin.transform(source, id)
  const grouped = /\.katex :is\(\.fontsize-ensurer,\.katex-sizing\)(\.reset-size\d+\.size\d+)/g
  assert.equal(result.match(grouped).length, rules.length)
  assert.equal(result.replace(grouped, '.katex .fontsize-ensurer$1,.katex .katex-sizing$1'), source)
  const different =
    '.katex .fontsize-ensurer.reset-size1.size2,.katex .katex-sizing.reset-size1.size3{font-size:1em}'
  assert.equal(plugin.transform(different, id), different)
  assert.equal(plugin.transform('.custom ' + rules[0], id), '.custom ' + rules[0])
  assert.equal(plugin.transform(source, 'unrelated.css'), undefined)
})
