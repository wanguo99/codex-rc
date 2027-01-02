// Source census, always parsed from the pinned export. No mutations of the product.
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join, resolve, relative, dirname, basename } from 'node:path'
import { readFileSync, readdirSync, writeFileSync } from 'node:fs'
import assert from 'node:assert/strict'

const lab = resolve(process.argv[2])
const root = join(lab, 'original/frontend')
const require = createRequire(join(lab, 'run/frontend/package.json'))
const sfc = require('vue/compiler-sfc')
const dom = require('@vue/compiler-dom')
const ts = require('typescript')
const css = require('postcss')
const catalog = {}
const controls = []
const counts = {}
const bump = (key) => (counts[key] = (counts[key] || 0) + 1)
const short = (value) => value.replace(/\s+/g, ' ').trim().slice(0, 104)
const native = new Set(['a', 'button', 'input', 'textarea', 'select', 'summary', 'option', 'form'])
const files = readdirSync(root, { recursive: true, withFileTypes: true })
  .filter((f) => f.isFile())
  .map((f) => relative(root, join(f.parentPath, f.name)))
  .sort()

for (const path of files) {
  const item = (catalog[path] = { nodes: [], imports: [], hits: [], units: [] })
  if (path.endsWith('generated-api-v2.ts')) {
    const spec = JSON.parse(readFileSync(join(root, '../docs/api-v2.json'), 'utf8'))
    const file = ts.createSourceFile(
      path,
      readFileSync(join(root, path), 'utf8'),
      ts.ScriptTarget.Latest,
      true,
    )
    assert.equal(file.parseDiagnostics.length, 0, path)
    const line = (pos) => file.getLineAndCharacterOfPosition(pos).line + 1
    const keys = new Map()
    const numbers = new Map(
      readFileSync(new URL('./http.txt', import.meta.url), 'utf8')
        .trimEnd()
        .split('\n')
        .map((row) => [row.slice(5), row.slice(0, 4)]),
    )
    for (const [url, methods] of Object.entries(spec.paths)) {
      for (const [method, def] of Object.entries(methods)) {
        assert.ok(def.operationId && !keys.has(def.operationId))
        const key = numbers.get(method.toUpperCase() + ' ' + url)
        assert.ok(key, method + ' ' + url)
        keys.set(def.operationId, { key, url, method })
      }
    }
    const members = (name) => file.statements.find((n) => n.name?.text === name).members
    const sent = new Set(),
      declared = new Set(),
      schemas = new Set()
    const mark = (n, kind, label) => {
      const unit = [line(n.getStart(file)), line(n.end), kind, label]
      item.units.push(unit)
      item.nodes.push(unit)
      bump(kind)
    }
    for (const n of members('paths')) {
      const url = n.name.text
      assert.ok(spec.paths[url])
      mark(n, 'path', url)
      for (const method of n.type.members) {
        if (!ts.isIndexedAccessTypeNode(method.type)) continue
        assert.equal(method.type.objectType.getText(file), 'operations')
        const op = method.type.indexType.literal.text
        const rec = keys.get(op)
        assert.ok(rec && rec.url === url && rec.method === method.name.text && !sent.has(op), op)
        sent.add(op)
        mark(method, 'method', rec.key)
      }
    }
    for (const n of members('components').find((m) => m.name.text === 'schemas').type.members) {
      assert.ok(!schemas.has(n.name.text))
      schemas.add(n.name.text)
      mark(n, 'schema', n.name.text)
    }
    for (const n of members('operations')) {
      const op = n.name.text
      assert.ok(keys.has(op) && !declared.has(op), op)
      declared.add(op)
      mark(n, 'operation', keys.get(op).key)
    }
    assert.deepEqual(schemas, new Set(Object.keys(spec.components.schemas)))
    assert.deepEqual(sent, new Set(keys.keys()))
    assert.deepEqual(declared, sent)
    item.units.sort((a, b) => a[0] - b[0])
    continue
  }
  if (path.endsWith('.mjs') || (path.startsWith('tests/') && path.endsWith('.ts'))) {
    // Index direct test imports separately from production controls.
    const file = ts.createSourceFile(
      path,
      readFileSync(join(root, path), 'utf8'),
      ts.ScriptTarget.Latest,
      true,
      path.endsWith('.mjs') ? ts.ScriptKind.JS : ts.ScriptKind.TS,
    )
    assert.equal(file.parseDiagnostics.length, 0, path)
    const line = (pos) => file.getLineAndCharacterOfPosition(pos).line + 1
    for (const n of file.statements) {
      const kind = ts.isVariableStatement(n) ? 'VariableStatement' : ts.SyntaxKind[n.kind]
      item.units.push([line(n.getStart(file)), line(n.end), kind, ''])
    }
    function collect(n) {
      if (
        ts.isCallExpression(n) &&
        /^(?:it|test)(?:\.(?:skip|todo|only))?$/.test(n.expression.getText(file))
      ) {
        const unit = [line(n.getStart(file)), line(n.end), 'test', short(n.arguments[0]?.getText(file) || '')]
        item.units.push(unit)
        item.nodes.push(unit)
        bump('test')
      }
      if ((ts.isImportDeclaration(n) || ts.isExportDeclaration(n)) && n.moduleSpecifier)
        item.imports.push(n.moduleSpecifier.text)
      if (ts.isCallExpression(n) && n.expression.kind === ts.SyntaxKind.ImportKeyword && n.arguments[0]?.text)
        item.imports.push(n.arguments[0].text)
      ts.forEachChild(n, collect)
    }
    collect(file)
    continue
  }
  if (path.startsWith('tests/')) continue
  if (!/\.(vue|ts|css|js|html)$/.test(path)) continue
  const source = readFileSync(join(root, path), 'utf8')
  function node(kind, start, end, label = '') {
    assert(start > 0 && end >= start, path + ' ' + kind)
    item.nodes.push([start, end, kind, short(label)])
    bump(kind)
  }
  function template(text, offset) {
    const tree = dom.parse(text)
    function walk(n) {
      if (n.type === 1) {
        const start = offset + n.loc.start.line
        const end = offset + n.loc.end.line
        const props = n.props.filter((p) => p.type === 7)
        const events = props.filter((p) => ['on', 'model'].includes(p.name))
        const interactive =
          native.has(n.tag) ||
          events.length ||
          n.props.some((p) => ['tabindex', 'contenteditable', 'role'].includes(p.name))
        const attrs = n.props.filter((p) =>
          ['aria-label', 'title', 'placeholder', 'role', 'href', 'name', 'value', 'type'].includes(p.name),
        )
        const label = short(
          [
            ...attrs.map((p) => p.value?.content || ''),
            ...n.children.filter((c) => c.type === 2 || c.type === 5).map((c) => c.loc.source),
          ].join(' '),
        )
        const last = Math.max(start, ...n.props.map((p) => offset + p.loc.end.line))
        const heading = n.tag + ' ' + label
        node('element', start, end, heading)
        if (native.has(n.tag)) bump('tag.' + n.tag)
        if (n.tag === 'component' || n.tag === 'Teleport' || n.tag === 'slot') bump(n.tag)
        for (const p of props) {
          node('v-' + p.name, offset + p.loc.start.line, offset + p.loc.end.line, p.loc.source)
          // A directive can itself contain a request, e.g. canceling enrollment.
          if (p.name === 'on' && p.exp?.content)
            script(p.exp.content, offset + p.exp.loc.start.line - 1, true)
        }
        if (interactive || n.tag === 'TutorialCommand') {
          const type =
            n.tagType === 1 || n.tag === 'slot'
              ? 'relay'
              : native.has(n.tag) || events.length || n.tag === 'TutorialCommand'
                ? 'entry'
                : 'state'
          const actions = events.map((p) => short(p.loc.source)).join(' ')
          item.hits.push([start, last, type, heading.trim(), actions])
          controls.push([basename(path), start, last, type, heading.trim(), actions].join('\t'))
        }
      }
      for (const child of n.children || []) walk(child)
    }
    walk(tree)
  }
  const browserObjects = new Set([
    'window',
    'document',
    'navigator',
    'sessionStorage',
    'localStorage',
    'location',
    'history',
    'globalThis',
    'indexedDB',
    'URL',
    'Notification',
    'FileReader',
    'self',
    'caches',
  ])
  const interactions = new Set([
    'focus',
    'blur',
    'requestSubmit',
    'scrollTo',
    'scrollIntoView',
    'click',
    'select',
    'scrollBy',
    'composedPath',
    'showModal',
    'setPointerCapture',
    'releasePointerCapture',
    'setSelectionRange',
    'requestFullscreen',
    'setRangeText',
    'preventDefault',
    'stopPropagation',
    'setData',
    'getData',
    'setDragImage',
    'toBlob',
    'getContext',
    'requestPointerLock',
  ])
  function script(text, offset, inline = false) {
    const file = ts.createSourceFile(path, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS)
    assert.equal(file.parseDiagnostics.length, 0, path)
    const line = (pos) => file.getLineAndCharacterOfPosition(pos).line + offset + 1
    function visit(n) {
      const name = n.name?.getText(file)
      const loc = (kind) => {
        if (
          !inline ||
          ['network', 'WebSocket', 'setTimeout', 'setInterval', 'addEventListener'].includes(kind)
        )
          node(kind, line(n.getStart(file)), line(n.end), name || n.getText(file))
      }
      // Check platform calls even if a listener's outer expression was already linked.
      const base = ts.isPropertyAccessExpression(n) && n.expression.getText(file)
      const platform =
        browserObjects.has(base) &&
        (base !== 'history' || ['state', 'back', 'pushState', 'replaceState'].includes(n.name.text)) &&
        (base !== 'window' || !['resetsAt', 'durationMinutes', 'kind'].includes(n.name.text)) &&
        (base !== 'self' || n.name.text !== 'renderToken')
      const receiver = (ts.isCallExpression(n) || ts.isNewExpression(n)) && n.expression.getText(file)
      const nativeCall =
        receiver &&
        ((receiver.includes('.') &&
          receiver !== 'cache.select' &&
          interactions.has(receiver.split('.').at(-1))) ||
          [
            'FileReader',
            'ClipboardItem',
            'Image',
            'TextDecoder',
            'URL',
            'Blob',
            'Notification',
            'matchMedia',
            'createImageBitmap',
            'alert',
            'prompt',
          ].includes(receiver))
      if (path !== 'vite.config.ts' && (platform || nativeCall))
        node('browser-operation', line(n.getStart(file)), line(n.end), platform ? n.getText(file) : receiver)
      if (ts.isImportDeclaration(n) || (ts.isExportDeclaration(n) && n.moduleSpecifier)) {
        loc('import')
        item.imports.push(n.moduleSpecifier.text)
      } else if (ts.isImportTypeNode(n)) {
        const target = n.argument.literal?.text
        if (target) item.imports.push(target)
      } else if (ts.isFunctionDeclaration(n) || ts.isMethodDeclaration(n)) loc('function')
      else if (ts.isVariableDeclaration(n)) loc('variable')
      else if (ts.isArrowFunction(n) || ts.isFunctionExpression(n)) loc('callback')
      else if (ts.isInterfaceDeclaration(n) || ts.isTypeAliasDeclaration(n)) loc('type')
      else if (ts.isIfStatement(n) || ts.isConditionalExpression(n) || ts.isCaseClause(n)) loc('branch')
      else if (ts.isClassDeclaration(n)) loc('class')
      else if (ts.isCallExpression(n) || ts.isNewExpression(n)) {
        const call = n.expression.getText(file)
        const id = call.split('.').at(-1)
        if (n.expression.kind === ts.SyntaxKind.ImportKeyword) {
          item.imports.push(n.arguments[0]?.text)
          loc('lazy')
        } else if (
          [
            'addEventListener',
            'addListener',
            'setInterval',
            'setTimeout',
            'onMounted',
            'onBeforeUnmount',
            'watch',
            'watchEffect',
            'requestAnimationFrame',
            'ResizeObserver',
            'IntersectionObserver',
            'MutationObserver',
            'matchMedia',
            'Worker',
            'WebSocket',
            'onScopeDispose',
            'onUnmounted',
            'queueMicrotask',
            'BroadcastChannel',
            'createElement',
            'createApp',
            'onData',
            'onBinary',
            'onResize',
            'onPaste',
            'removeEventListener',
            'removeListener',
          ].includes(id)
        )
          loc(id)
        else if (call === 'navigator.locks.request') loc('browser-lock')
        else if (
          (call === 'read' &&
            path.endsWith('/apiV2.ts') &&
            n.typeArguments?.[0]?.getText(file).includes('ItemContentResponse')) ||
          (call === 'cache.addAll' && path === 'public/sw.js') ||
          [
            'getWorkspace',
            'request',
            'submitOperation',
            'getWhenAvailable',
            'uploadFile',
            'fetch',
            'sendBeacon',
            'XMLHttpRequest',
          ].includes(id) ||
          (id === 'get' && !call.includes('.'))
        )
          loc('network')
        else if (['postMessage', 'send', 'emit', 'dispatchEvent'].includes(id)) loc('signal')
        else if (id === 'URL' && n.arguments?.[0]?.text?.startsWith('.'))
          item.imports.push(n.arguments[0].text)
      } else if (
        ts.isBinaryExpression(n) &&
        n.operatorToken.kind === ts.SyntaxKind.EqualsToken &&
        /[.]on[a-z]+$/.test(n.left.getText(file))
      )
        loc('dom-handler')
      if (
        (ts.isStringLiteralLike(n) || ts.isTemplateExpression(n)) &&
        /<(?:button|a |input|summary)\b/.test(n.getText(file))
      )
        loc('html-control')
      ts.forEachChild(n, visit)
    }
    for (const statement of file.statements) {
      const a = line(statement.getStart(file))
      const b = line(statement.end)
      const label =
        statement.name?.getText(file) || statement.declarationList?.declarations[0]?.name?.getText(file) || ''
      item.units.push([
        a,
        b,
        ts.isVariableStatement(statement) ? 'VariableStatement' : ts.SyntaxKind[statement.kind],
        short(label),
      ])
    }
    visit(file)
  }
  function styles(text, offset) {
    const root = css.parse(text, { from: path })
    root.walkRules((n) => node('style', offset + n.source.start.line, offset + n.source.end.line, n.selector))
    root.walkAtRules((n) =>
      node('@' + n.name, offset + n.source.start.line, offset + n.source.end.line, n.params),
    )
  }
  if (path.endsWith('.vue')) {
    const { descriptor: d, errors } = sfc.parse(source, { filename: path })
    assert.deepEqual(errors, [], path)
    for (const part of [d.script, d.scriptSetup, d.template, ...d.styles].filter(Boolean)) {
      item.units.push([part.loc.start.line, part.loc.end.line, part.type, ''])
      const fn = { script, template, style: styles }[part.type]
      fn(part.content, part.loc.start.line - 1)
    }
  } else if (path.endsWith('.css')) styles(source, 0)
  else if (path.endsWith('.html')) template(source, 0)
  else script(source, 0)
  item.nodes.sort((a, b) => a[0] - b[0] || a[1] - b[1])
}
// The Vite plugin injects two assets into index.html. The service worker also
// preloads the manifest and both icons, which are referenced by their public URLs.
const connect = (from, to, match) => {
  assert.ok(catalog[from] && catalog[to], from + ' -> ' + to)
  assert.ok(readFileSync(join(root, from), 'utf8').includes(match), match)
  catalog[from].imports.push('./' + relative(dirname(from), to))
}
connect('index.html', 'public/assets/boot.js', '/assets/boot.js')
connect('index.html', 'src/main.ts', '/src/main.ts')
connect('index.html', 'public/manifest.webmanifest', './manifest.webmanifest')
connect('index.html', 'public/icons/icon-192.png', '/icons/icon-192.png')
connect('src/startApp.ts', 'public/sw.js', "register('/sw.js')")
connect('vite.config.ts', 'index.html', "bundle['index.html']")
for (const icon of ['icon-192.png', 'icon-512.png']) {
  connect('public/manifest.webmanifest', 'public/icons/' + icon, '/icons/' + icon)
  connect('public/sw.js', 'public/icons/' + icon, '/icons/' + icon)
}
connect('public/sw.js', 'public/manifest.webmanifest', '/manifest.webmanifest')
for (const [path, item] of Object.entries(catalog)) {
  item.imports = [
    ...new Set(
      item.imports
        .filter((name) => name?.startsWith('.'))
        .map((name) => {
          const candidate = relative(root, resolve(root, dirname(path), name))
          const target = [candidate, candidate + '.ts', candidate + '.vue', candidate + '/index.ts'].find(
            (p) => catalog[p],
          )
          assert(target, path + ' imports ' + name)
          return target
        }),
    ),
  ].sort()
}
// Keep the supplementary tests separate from the product tree files.
const supplements = {}
const tests = fileURLToPath(new URL('../tests/', import.meta.url))
for (const path of readdirSync(tests, { recursive: true })
  .filter((f) => f.endsWith('.mjs'))
  .sort()) {
  const name = 'docs/web-feature-inventory/tests/' + path
  const text = readFileSync(join(tests, path), 'utf8')
  const file = ts.createSourceFile(name, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS)
  assert.equal(file.parseDiagnostics.length, 0, name)
  const locations = []
  const markers = []
  const line = (pos) => file.getLineAndCharacterOfPosition(pos).line + 1
  function visit(n) {
    if (ts.isCallExpression(n) && /^(?:it|test)(?:\.(?:skip|todo|only))?$/.test(n.expression.getText(file))) {
      assert.match(n.expression.getText(file), /^(it|test)$/, name)
      locations.push([line(n.getStart(file)), line(n.end)])
    }
    ts.forEachChild(n, visit)
  }
  visit(file)
  for (const [i, raw] of text.split('\n').entries()) {
    const check = raw.match(/^\s*\/\/ CHECK (.+)$/)
    if (check) markers.push([i + 2, check[1].trim().split(/\s+/)])
  }
  supplements[name] = { locations, markers }
}
writeFileSync(join(lab, 'scan.json'), JSON.stringify({ counts, catalog, supplements }, null, 1))
writeFileSync(join(lab, 'controls.tsv'), controls.join('\n') + '\n')
console.log({ files: files.length, sites: controls.length, ...counts })
