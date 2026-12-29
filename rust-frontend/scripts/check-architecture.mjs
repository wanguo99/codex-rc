// Check boundaries, then report runtime cycles before any cycle involving type edges.
// Run --inventory to review reductions. Never automatically approve a larger budget.
import assert from 'node:assert/strict'
import { readFile, readdir } from 'node:fs/promises'
import { join, posix } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import ts from 'typescript'
import { compileTemplate, parse } from 'vue/compiler-sfc'

const extensions = ['.ts', '.vue', '.tsx', '.js', '.mjs']
const sourceRoot = fileURLToPath(new URL('../src/', import.meta.url))
const budget = new URL('../tests/fixtures/architecture-budget.json', import.meta.url)
const retired = new Set([
  'api.ts',
  'types.ts',
  'adapters/apiV2.ts',
  'adapters/ports.ts',
  'workspace/readFailure.ts',
])
const composition = new Set(['app/RcApp.vue', 'app/SessionWorkspace.ts', 'app/useManagement.ts'])
const transports = new Set(['request', 'getWhenAvailable', 'uploadFile'])
const network = new Set(['fetch', 'WebSocket', 'EventSource', 'XMLHttpRequest', 'sendBeacon'])
const browser = new Set([
  'window',
  'document',
  'navigator',
  'localStorage',
  'sessionStorage',
  'location',
  'File',
  'HTMLElement',
])

async function collect(folder = '', files = new Map()) {
  for (const entry of await readdir(join(sourceRoot, folder), { withFileTypes: true })) {
    const name = posix.join(folder, entry.name)
    if (entry.isDirectory()) await collect(name, files)
    else if (extensions.includes(posix.extname(name))) {
      files.set(name, name === 'generated-api-v2.ts' ? '' : await readFile(join(sourceRoot, name), 'utf8'))
    }
  }
  return files
}

function script(name, raw) {
  if (!name.endsWith('.vue')) return raw
  const { descriptor, errors } = parse(raw, { filename: name })
  assert.equal(errors.length, 0, name + ': ' + errors.join(', '))
  const scripts = [descriptor.script, descriptor.scriptSetup]
    .map((block) => (block?.src ? `import '${block.src}'` : (block?.content ?? '')))
    .join('\n')
  if (!descriptor.template) return scripts
  const template = compileTemplate({
    filename: name,
    id: 'architecture',
    source: descriptor.template.content,
    compilerOptions: { expressionPlugins: ['typescript'] },
  })
  assert.equal(template.errors.length, 0, name + ': ' + template.errors.join(', '))
  return scripts + '\n' + template.code
}

function localTarget(files, from, specifier) {
  const path = specifier.split(/[?#]/, 1)[0]
  if (!path.startsWith('.') && !path.startsWith('/src/') && !path.startsWith('@/')) return
  const base = path.startsWith('.')
    ? posix.join(posix.dirname(from), path)
    : path.replace(/^(?:@|\/src)\//, '')
  const candidates = [base, ...extensions.flatMap((ext) => [base + ext, base + '/index' + ext])]
  if (base.endsWith('.js')) candidates.push(base.slice(0, -3) + '.ts')
  const target = candidates.find((p) => files.has(p))
  if (!target && (!posix.extname(base) || extensions.includes(posix.extname(base)))) {
    throw new Error(`${from}: unresolved local module ${specifier}`)
  }
  return target
}

function runtimeImport(node) {
  if (ts.isExportDeclaration(node))
    return (
      !node.isTypeOnly &&
      (!node.exportClause ||
        !ts.isNamedExports(node.exportClause) ||
        node.exportClause.elements.some((e) => !e.isTypeOnly))
    )
  const clause = node.importClause
  if (!clause || clause.name) return !clause?.isTypeOnly
  return (
    !clause.isTypeOnly &&
    (!ts.isNamedImports(clause.namedBindings) ||
      !clause.namedBindings.elements.length ||
      clause.namedBindings.elements.some((e) => !e.isTypeOnly))
  )
}

function checkCycles(graph, kind) {
  const path = []
  const done = new Set()
  function visit(file) {
    if (done.has(file)) return
    const start = path.indexOf(file)
    if (start >= 0) throw new Error(kind + ' cycle: ' + [...path.slice(start), file].join(' -> '))
    path.push(file)
    for (const imported of graph.get(file)) visit(imported)
    path.pop()
    done.add(file)
  }
  for (const file of graph.keys()) visit(file)
}

export function inspect(files, { checkTypeCycles = false } = {}) {
  const typeEdges = []
  const counts = new Map()
  const graph = new Map([...files.keys()].map((file) => [file, new Set()]))
  for (const [file, raw] of files) {
    const layer = file.split('/')[0]
    const adapter = layer === 'adapters'
    const add = (kind) => {
      const key = file + ' :: ' + kind
      counts.set(key, (counts.get(key) ?? 0) + 1)
    }
    if (retired.has(file)) add('retired entry')
    const tree = ts.createSourceFile(
      file,
      script(file, raw),
      ts.ScriptTarget.Latest,
      true,
      file.endsWith('.tsx') ? ts.ScriptKind.TSX : ts.ScriptKind.TS,
    )
    assert.equal(tree.parseDiagnostics.length, 0, file + ': invalid syntax')
    // Bind local declarations, without loading libraries or resolving imported files.
    // A local quota variable named "window" is not the DOM global.
    const options = { noLib: true, noResolve: true, allowJs: true }
    const host = ts.createCompilerHost(options)
    host.getSourceFile = (name) => (name === 'source.ts' ? tree : undefined)
    const checker = ts.createProgram(['source.ts'], options, host).getTypeChecker()
    const methods = new Map()
    const templateMethods = new Map()
    const edge = (specifier, runtime, node) => {
      if (layer === 'domain' && /^(?:vue(?:\/|$)|@vue\/)/.test(specifier)) add('domain imports Vue')
      const target = localTarget(files, file, specifier)
      if (!target) return
      if (runtime) graph.get(file).add(target)
      else if (checkTypeCycles) typeEdges.push([file, target])
      const [other, feature] = target.split('/')
      if (
        other === 'features' &&
        !(layer === 'features' && file.split('/')[1] === feature) &&
        target !== `features/${feature}/index.ts`
      )
        add('private feature import ' + target)
      if (layer === 'domain' && (other !== 'domain' || target.endsWith('.vue')))
        add('domain dependency ' + target)
      else if (file !== 'adapters/v2/schema.ts' && target === 'generated-api-v2.ts') add('generated DTO')
      if (
        adapter &&
        (['app', 'application', 'auth', 'features', 'workspace'].includes(other) || target.endsWith('.vue'))
      )
        add('adapter dependency ' + target)
      if (layer === 'ports' && !['ports', 'domain'].includes(other)) add('port dependency ' + target)
      // Concrete bindings are confined to app composition, including type
      // imports. The bootstrap only checks deployment compatibility.
      if (
        other === 'adapters' &&
        !adapter &&
        !composition.has(file) &&
        !(file === 'startApp.ts' && target === 'adapters/deployment.ts') &&
        !['domain', 'ports', 'application', 'shared', 'features', 'auth'].includes(layer)
      )
        add('concrete adapter ' + target)
      if (
        ['application', 'shared', 'features', 'auth'].includes(layer) &&
        (['app', 'workspace', 'adapters', 'api.ts'].includes(other) ||
          (other === 'features' && layer !== 'features') ||
          (layer === 'shared' && other === 'application'))
      )
        add('upward dependency ' + target)
      if (adapter || !['api.ts', 'adapters/http/client.ts'].includes(target)) return
      const bindings = node.importClause?.namedBindings
      if (!bindings || !ts.isNamedImports(bindings)) {
        if (runtime) add('indirect HTTP import')
        return
      }
      for (const item of bindings.elements) {
        const name = (item.propertyName ?? item.name).text
        if (name === 'ApiSchema') add('generated DTO')
        if (runtime && transports.has(name) && !item.isTypeOnly) {
          add('imports ' + name)
          methods.set(checker.getSymbolAtLocation(item.name), name)
          templateMethods.set(item.name.text, name)
        }
      }
    }
    function walk(node) {
      if ((ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) && node.moduleSpecifier)
        edge(node.moduleSpecifier.text, runtimeImport(node), node)
      if (ts.isImportTypeNode(node) && ts.isLiteralTypeNode(node.argument))
        edge(node.argument.literal.text, false, node)
      if (ts.isCallExpression(node) && node.expression.kind === ts.SyntaxKind.ImportKeyword) {
        if (ts.isStringLiteralLike(node.arguments[0])) edge(node.arguments[0].text, true, node)
        else add('unresolved dynamic import')
      }
      if (ts.isIdentifier(node)) {
        const symbol = checker.getSymbolAtLocation(node)
        if (methods.has(symbol) && !ts.isImportSpecifier(node.parent)) add('uses ' + methods.get(symbol))
        if (layer === 'domain' && ts.isTypeReferenceNode(node.parent) && browser.has(node.text))
          add('browser type ' + node.text)
        if (!symbol && !(ts.isPropertyAccessExpression(node.parent) && node.parent.name === node)) {
          if (layer === 'domain' && browser.has(node.text)) add('browser ' + node.text)
          const socketConstant =
            node.text === 'WebSocket' &&
            ts.isPropertyAccessExpression(node.parent) &&
            ['CONNECTING', 'OPEN', 'CLOSING', 'CLOSED'].includes(node.parent.name.text)
          if (!adapter && network.has(node.text) && !socketConstant) add('network ' + node.text)
        }
      }
      if (!adapter && (ts.isPropertyAccessExpression(node) || ts.isElementAccessExpression(node))) {
        const base = node.expression
        const key = node.name?.text ?? node.argumentExpression?.text
        if (ts.isIdentifier(base) && base.text === '_ctx' && templateMethods.has(key))
          add('uses ' + templateMethods.get(key))
        if (network.has(key) && ts.isIdentifier(base) && base.text === '_ctx') add('network ' + key)
        if (
          network.has(key) &&
          ts.isPropertyAccessExpression(base) &&
          ts.isIdentifier(base.expression) &&
          base.expression.text === '_ctx' &&
          ['window', 'globalThis', 'navigator', 'self'].includes(base.name.text)
        )
          add('network ' + key)
        if (
          ts.isIdentifier(base) &&
          ['window', 'globalThis', 'navigator', 'self'].includes(base.text) &&
          !checker.getSymbolAtLocation(base)?.declarations?.length
        ) {
          if (network.has(key)) add('network ' + key)
          if (layer === 'domain' && browser.has(key)) add('browser ' + key)
        }
      }
      ts.forEachChild(node, walk)
    }
    walk(tree)
  }
  checkCycles(graph, 'Runtime')
  if (typeEdges.length) {
    for (const [file, target] of typeEdges) graph.get(file).add(target)
    checkCycles(graph, 'Type dependency')
  }
  return Object.fromEntries([...counts].sort(([a], [b]) => a.localeCompare(b, 'en')))
}

export function checkBudget(actual, allowed) {
  const drift = Object.entries(actual).filter(([key, count]) => count > (allowed[key] ?? 0))
  assert.ok(
    !drift.length,
    'New or expanded architecture violations:\n' + drift.map(([key, count]) => key + ' ' + count).join('\n'),
  )
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const files = await collect()
  const actual = inspect(files, { checkTypeCycles: true })
  if (process.argv.includes('--inventory')) console.log(JSON.stringify(actual, null, 2))
  else {
    checkBudget(actual, JSON.parse(await readFile(budget, 'utf8')))
    const requests = Object.keys(actual).filter((key) => key.endsWith(' :: imports request'))
    console.log(
      `PASS architecture: ${files.size} source files, ${requests.length} direct request importers outside adapters`,
    )
  }
}
