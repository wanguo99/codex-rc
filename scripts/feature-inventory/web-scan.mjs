// Scan the pinned sources, using the existing frontend lockfile's parser versions.
import { createRequire } from 'node:module'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
const require = createRequire(new URL('../../frontend/package.json', import.meta.url))
const ts = require('typescript')
const { parse } = require('@vue/compiler-sfc')
const { parse: template } = require('@vue/compiler-dom')
const [root] = process.argv.slice(2)

function scan(path) {
  const text = readFileSync(join(root, path), 'utf8')
  const isTest = path.startsWith('frontend/tests/')
  const rows = []
  function add(kind, start, end, owner, name, note = '') {
    const clean = (v, n) =>
      String(v ?? '')
        .trim()
        .replace(/\s+/g, ' ')
        .slice(0, n)
    rows.push([path, kind, start, end, clean(owner, 140), clean(name, 170), clean(note, 170)])
  }
  function script(content, offset) {
    const source = ts.createSourceFile(
      path + '.ts',
      content,
      ts.ScriptTarget.Latest,
      true,
      path.endsWith('.js') || path.endsWith('.mjs') || path.endsWith('.cjs')
        ? ts.ScriptKind.JS
        : ts.ScriptKind.TS,
    )
    if (source.parseDiagnostics.length)
      throw new Error('Parse error in ' + path + ' at ' + source.parseDiagnostics[0].start)
    const line = (pos) => source.getLineAndCharacterOfPosition(pos).line + offset
    const get = (n) => n?.getText(source) || ''
    const nameOf = (n) => get(n?.name) || get(n?.parent?.name)
    function visit(n, caller = '') {
      const start = line(n.getStart(source)),
        end = line(n.end)
      const emit = (kind, name, note) => add(kind, start, end, caller, name, note)
      let child = caller
      if (
        ts.isClassDeclaration(n) ||
        ts.isInterfaceDeclaration(n) ||
        ts.isTypeAliasDeclaration(n) ||
        ts.isEnumDeclaration(n)
      ) {
        child = nameOf(n) || 'default'
        emit('type', child)
      } else if (ts.isFunctionLike(n) && n.body) {
        const name = nameOf(n)
        const callee = ts.isCallExpression(n.parent) ? get(n.parent.expression) : ''
        child = name || (caller ? caller + ' › ' : '') + (callee || 'callback') + '@' + start
        emit(name ? 'fn' : 'lambda', child)
      } else if (ts.isVariableDeclaration(n) && n.initializer && !ts.isFunctionLike(n.initializer)) {
        emit('binding', get(n.name))
      } else if (ts.isCallExpression(n) || ts.isNewExpression(n)) {
        const fn = get(n.expression)
        const arg = n.arguments?.[0]
        const title = ts.isStringLiteralLike(arg ?? n) ? arg.text : get(arg).split('\n')[0]
        const test = isTest && /^(?:test|it)(?:\.(?:skip|only|todo))?$/.test(fn)
        // HTTP adapter helpers are local names. A generic get() elsewhere may just be a Map lookup.
        const adapterCall =
          (path === 'frontend/src/adapters/apiV2.ts' &&
            (fn === 'get' || fn === 'getWorkspace' || (fn === 'read' && caller === 'readItemContent'))) ||
          (path.startsWith('frontend/src/adapters/') &&
            ['readOperation', 'reviewOperation', 'submitOperation'].includes(fn))
        const network =
          adapterCall ||
          (fn !== 'navigator.locks.request' &&
            /(?:^|\.)(?:request|fetch|getWhenAvailable|openSocket|WebSocket|uploadFile|send|subscribeEvents|EventSource)$/.test(
              fn,
            ))
        if (test) child = title
        const kind = test
          ? 'test'
          : /^assert(?:\.|$)/.test(fn)
            ? 'assert'
            : /(?:^|\.)(?:addEventListener|removeEventListener|emit|dispatchEvent|postMessage|onmessage|onMounted|onUnmounted|onBeforeUnmount|onBeforeMount|watch|watchEffect|onActivated|setInterval|setTimeout|requestAnimationFrame)$/.test(
                  fn,
                )
              ? 'hook'
              : network
                ? 'network'
                : /Storage\.|(?:getItem|setItem|removeItem)$|^caches\./.test(fn)
                  ? 'storage'
                  : 'call'
        emit(kind, test ? title : fn, test || kind === 'call' || isTest ? '' : title)
      } else if (
        ts.isIfStatement(n) ||
        ts.isConditionalExpression(n) ||
        ts.isSwitchStatement(n) ||
        ts.isCaseClause(n) ||
        ts.isCatchClause(n) ||
        ts.isDefaultClause(n) ||
        ts.isForStatement(n) ||
        ts.isWhileStatement(n) ||
        ts.isForOfStatement(n) ||
        ts.isForInStatement(n) ||
        (ts.isBinaryExpression(n) && ['&&', '||', '??'].includes(get(n.operatorToken)))
      ) {
        emit('branch', ts.SyntaxKind[n.kind], isTest ? '' : get(n.expression ?? n.condition ?? n.left))
      } else if (
        ts.isStringLiteralLike(n) &&
        !isTest &&
        /^(?:initialized?|(?:account|accountSession|item|mcpServer)\/[\w/-]+)$/.test(n.text)
      ) {
        emit('rpc', n.text)
      } else if (ts.isStringLiteralLike(n) && !isTest && /[\u4e00-\u9fff]/u.test(n.text)) {
        emit('text', n.text)
      }
      ts.forEachChild(n, (c) => visit(c, child))
    }
    visit(source)
  }
  function markup(content, offset) {
    const dom = template(content, { comments: false })
    function walk(n, parent = '') {
      if (n.type === 2 && n.content.trim())
        add('text', n.loc.start.line + offset, n.loc.end.line + offset, parent, n.content)
      if (n.type === 1) {
        const row = (kind, prop, name, value) =>
          add(kind, prop.loc.start.line + offset, prop.loc.end.line + offset, n.tag, name, value)
        const attr = n.props.find((p) =>
          ['aria-label', 'title', 'placeholder', 'role', 'name', 'id'].includes(p.name),
        )
        const hint = attr?.value?.content || n.children.find((c) => c.type === 2 && c.content.trim())?.content
        if (
          n.tagType === 1 ||
          [
            'button',
            'textarea',
            'input',
            'select',
            'option',
            'form',
            'a',
            'dialog',
            'details',
            'summary',
            'label',
          ].includes(n.tag) ||
          attr
        )
          add(
            n.tagType === 1 ? 'component' : 'control',
            n.loc.start.line + offset,
            n.loc.end.line + offset,
            parent,
            n.tag,
            hint,
          )
        for (const p of n.props) {
          if (p.type === 7) {
            const key = p.name + (p.arg ? ':' + p.arg.content : '')
            const kind = ['on', 'model'].includes(p.name)
              ? 'event'
              : ['if', 'else', 'else-if', 'show', 'for'].includes(p.name)
                ? 'guard'
                : 'directive'
            row(
              kind,
              p,
              key + (p.modifiers?.length ? '.' + p.modifiers.map((m) => m.content ?? m).join('.') : ''),
              p.exp?.content,
            )
          } else if (p.value && ['aria-label', 'title', 'placeholder', 'alt'].includes(p.name))
            row('text', p, p.name, p.value.content)
        }
      }
      if (n.type === 5)
        add('interpolation', n.loc.start.line + offset, n.loc.end.line + offset, parent, n.content.content)
      for (const c of n.children ?? []) walk(c, n.tag ?? parent)
    }
    walk(dom)
  }
  function css(content, offset) {
    const postcss = require('postcss')
    postcss.parse(content, { from: path }).walk((n) => {
      if (n.type === 'rule' || n.type === 'atrule') {
        add(
          n.type === 'rule' ? 'style' : 'media',
          offset + n.source.start.line,
          offset + n.source.end.line,
          n.parent.name || '',
          n.selector || '@' + n.name + ' ' + n.params,
        )
      }
    })
  }
  if (path.endsWith('.vue')) {
    const { descriptor: d, errors } = parse(text, { filename: path })
    if (errors.length) throw new Error(path + ' ' + errors[0])
    for (const b of [d.script, d.scriptSetup].filter(Boolean)) script(b.content, b.loc.start.line)
    if (d.template) markup(d.template.content, d.template.loc.start.line - 1)
    for (const b of d.styles) css(b.content, b.loc.start.line - 1)
  } else if (path.endsWith('.css')) css(text, 0)
  else if (path.endsWith('.html')) {
    markup(text, 0)
    for (const m of text.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)) {
      script(m[1], text.slice(0, m.index + m[0].indexOf('>') + 1).split('\n').length)
    }
  } else script(text, 1)
  return rows
}
const files = JSON.parse(readFileSync(0, 'utf8'))
for (const file of files) process.stdout.write(JSON.stringify(scan(file)) + '\n')
