// Supplement quality:architecture by checking paths through neutral modules.
// Keep layer and composition rules in the frontend's existing checker.
import { readdirSync, readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { join, posix } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { checkBudget, inspect } from '../../frontend/scripts/check-architecture.mjs'

const frontend = new URL('../../frontend/', import.meta.url)
const require = createRequire(new URL('package.json', frontend))
const ts = require('typescript')
const { parse, compileTemplate } = require('vue/compiler-sfc')
const extensions = ['.ts', '.vue', '.tsx', '.js', '.mjs']

// The direct checker already validates syntax, local resolution, dynamic
// literals and both cycle graphs. The extra walk needs only module names.
function dependencies(file, text) {
  const scripts = []
  if (!file.endsWith('.vue')) scripts.push(text)
  else {
    const { descriptor } = parse(text, { filename: file })
    for (const block of [descriptor.script, descriptor.scriptSetup]) {
      if (block) scripts.push(block.src ? 'import ' + JSON.stringify(block.src) : block.content)
    }
    const source = descriptor.template?.content
    if (source && /\bimport\b/.test(source)) {
      scripts.push(
        compileTemplate({
          filename: file,
          id: 'layers',
          source,
          compilerOptions: { expressionPlugins: ['typescript'] },
        }).code,
      )
    }
  }
  // preProcessFile skips namespace re-exports, so use the unbound AST.
  const kind = file.endsWith('.tsx') ? ts.ScriptKind.TSX : ts.ScriptKind.TS
  const tree = ts.createSourceFile(file, scripts.join('\n'), ts.ScriptTarget.Latest, false, kind)
  const specs = []
  function walk(node) {
    if ((ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) && node.moduleSpecifier)
      specs.push(node.moduleSpecifier.text)
    if (ts.isImportTypeNode(node) && ts.isLiteralTypeNode(node.argument))
      specs.push(node.argument.literal.text)
    if (ts.isCallExpression(node) && node.expression.kind === ts.SyntaxKind.ImportKeyword)
      specs.push(node.arguments[0].text)
    ts.forEachChild(node, walk)
  }
  walk(tree)
  return specs
}

function local(files, file, specifier) {
  const path = specifier.split(/[?#]/, 1)[0]
  if (!/^(?:\.|@\/|\/src\/)/.test(path)) return
  const base = path.startsWith('.')
    ? posix.join(posix.dirname(file), path)
    : path.replace(/^(?:@|\/src)\//, '')
  if (files.has(base)) return base
  for (const ext of extensions) {
    if (files.has(base + ext)) return base + ext
    if (files.has(base + '/index' + ext)) return base + '/index' + ext
  }
  if (base.endsWith('.js') && files.has(base.slice(0, -3) + '.ts')) return base.slice(0, -3) + '.ts'
}

// Keep public feature barrels, adapter implementations and composition
// entry points as boundaries. Their internals belong to the direct checker.
// Bridges may chain, including a lower layer going through another lower layer.
const bridge = (file) => !/^(?:app|adapters|features|workspace|domain|ports)\//.test(file)

export function inspectPaths(files) {
  checkBudget(inspect(files, { checkTypeCycles: true }), {})
  const graph = new Map()
  for (const [file, text] of files) {
    // The direct check restricts these layers to domain and ports alone.
    if (/^(?:domain|ports)\//.test(file)) continue
    const targets = dependencies(file, text)
      .map((spec) => local(files, file, spec))
      .filter(Boolean)
    graph.set(file, new Set(targets))
  }
  const witnesses = new Map()
  const projected = new Map()
  for (const file of graph.keys()) {
    if (!file.includes('/')) continue
    const queue = new Map([[file, []]])
    const imports = []
    for (const [via, path] of queue) {
      if (via !== file && !bridge(via)) continue
      for (const target of graph.get(via)) {
        if (queue.has(target)) continue
        queue.set(target, [...path, via])
        if (via === file) continue
        // The same original layer rules apply to type-only dependencies.
        imports.push('import type {} from ' + JSON.stringify('/src/' + target))
        witnesses.set(file + ' ' + target, [...path, via, target].join(' -> '))
        if (!projected.has(target)) projected.set(target, '')
      }
    }
    if (imports.length) projected.set(file, imports.join('\n'))
  }
  for (const [file, text] of projected)
    if (file.endsWith('.vue')) projected.set(file, '<script lang="ts">export {}\n' + text + '</script>')
  const indirect = inspect(projected, { checkTypeCycles: true })
  const results = {}
  for (const [issue, count] of Object.entries(indirect)) {
    const route = witnesses.get(issue.split(' :: ')[0] + ' ' + issue.split(' ').at(-1))
    results[route ? issue + ' via ' + route : issue] = count
  }
  checkBudget(results, {})
  return witnesses.size
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const root = fileURLToPath(new URL('src/', frontend))
  const files = new Map()
  for (const file of readdirSync(root, { recursive: true }).sort()) {
    if (extensions.includes(posix.extname(file)))
      files.set(file, file === 'generated-api-v2.ts' ? '' : readFileSync(join(root, file), 'utf8'))
  }
  const paths = inspectPaths(files)
  console.log(`PASS architecture: ${files.size} files, ${paths} indirect dependencies`)
}
