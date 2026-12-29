import assert from 'node:assert/strict'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { fileURLToPath, pathToFileURL } from 'node:url'
import hljs from 'highlight.js/lib/core'
import ts from 'typescript'
import { build } from 'vite'
import config from '../vite.config.ts'

const examples = {
  css: 'section:has(a:focus-visible) { color: var(--ink); font-weight: 600; }',
  sql: 'SELECT COUNT(id) FROM example WHERE title IS NOT NULL GROUP BY id;',
  python: 'def sample(value: str):\n    return value.strip()',
  bash: 'if [[ -n "$sample" ]]; then echo "$sample"; fi',
}

// Compare the build rewrite against a separate parser. Do not count commented
// words, multi-word phrases or arrays that contain non-literal expressions.
function lists(source) {
  const records = []
  const tree = ts.createSourceFile('language.js', source, ts.ScriptTarget.Latest)
  function visit(node) {
    if (
      ts.isArrayLiteralExpression(node) &&
      node.elements.length >= 12 &&
      node.elements.every((item) => ts.isStringLiteral(item) && !item.text.includes(' '))
    )
      records.push(node.elements.map((item) => item.text))
    ts.forEachChild(node, visit)
  }
  visit(tree)
  return records
}

test('production grammars keep every keyword and produce identical markup and relevance', async (t) => {
  const plugin = config.plugins.find((item) => item.name === 'codex-rc-keyword-lists')
  for (const result of [null, { id: 'renamed/css.js' }])
    await assert.rejects(
      plugin.buildStart.call({
        resolve: async () => result,
        error: (message) => {
          throw new Error(message)
        },
      }),
      /Expected the installed highlight.js module/,
    )
  const root = await mkdtemp(join(tmpdir(), 'rc-keywords-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  const modules = Object.keys(examples).map((language) => [
    language,
    fileURLToPath(import.meta.resolve('highlight.js/lib/languages/' + language)),
  ])
  await build({
    configFile: false,
    publicDir: false,
    logLevel: 'silent',
    plugins: [plugin],
    build: {
      outDir: join(root, 'out'),
      minify: config.build.minify,
      terserOptions: config.build.terserOptions,
      rollupOptions: {
        input: Object.fromEntries(modules),
        preserveEntrySignatures: 'strict',
        output: { entryFileNames: '[name].mjs' },
      },
    },
  })
  for (const [language, id] of modules) {
    const source = await readFile(id, 'utf8')
    const rewritten = plugin.transform(source, id)
    const original = lists(source)
    const packed = [...rewritten.matchAll(/"([\w| -]+)"\.split\(' '\)/g)].map((match) => match[1].split(' '))
    assert.deepEqual(packed, original, language)
    assert.throws(
      () =>
        plugin.transform.call(
          {
            error: (message) => {
              throw new Error(message)
            },
          },
          '',
          id,
        ),
      /Review highlight/,
    )
    const stock = hljs.newInstance()
    const compact = hljs.newInstance()
    stock.registerLanguage(language, (await import(pathToFileURL(id))).default)
    compact.registerLanguage(
      language,
      (await import(pathToFileURL(join(root, 'out', language + '.mjs')))).default,
    )
    for (const code of [examples[language], ...original.map((words) => words.join(' '))]) {
      const { value, relevance, illegal } = compact.highlight(code, { language, ignoreIllegals: true })
      const expected = stock.highlight(code, { language, ignoreIllegals: true })
      assert.deepEqual(
        { value, relevance, illegal },
        { value: expected.value, relevance: expected.relevance, illegal: expected.illegal },
      )
    }
  }
})
