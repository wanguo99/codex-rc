// Resolve TAP titles against the lab's test declarations without running its code.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import path from 'node:path'

const ts = createRequire(path.resolve('frontend/package.json'))('typescript')
const lab = path.resolve(process.argv[2])
const { names, files } = JSON.parse(readFileSync(0, 'utf8'))
const { suite } = JSON.parse(readFileSync(path.join(lab, 'run.json')))
const base = suite === 'history' ? 'tests' : 'run/frontend/tests'
const prefix = suite === 'history' ? 'docs/web-feature-inventory/tests/' : 'frontend/tests/'
const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
function pattern(expr) {
  if (ts.isStringLiteralLike(expr)) return escape(expr.text)
  if (ts.isParenthesizedExpression(expr)) return pattern(expr.expression)
  if (ts.isConditionalExpression(expr))
    return '(?:' + pattern(expr.whenTrue) + '|' + pattern(expr.whenFalse) + ')'
  if (ts.isTemplateExpression(expr))
    return (
      escape(expr.head.text) +
      expr.templateSpans.map((part) => pattern(part.expression) + escape(part.literal.text)).join('')
    )
  if (ts.isBinaryExpression(expr) && expr.operatorToken.kind === ts.SyntaxKind.PlusToken)
    return pattern(expr.left) + pattern(expr.right)
  return '.*'
}
const sites = []
const visited = new Set()
function resolveFile(file, entry) {
  if (visited.has(file)) return
  visited.add(file)
  if (!file.endsWith('.mjs') || file.split('/').includes('..') || path.isAbsolute(file))
    throw Error('Invalid test path')

  const source = readFileSync(path.join(lab, base, file), 'utf8')
  const ast = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS)
  assert.equal(ast.parseDiagnostics.length, 0, 'Unparseable test source ' + file)
  const wrappers = new Map()
  for (const node of ast.statements) {
    if (ts.isImportDeclaration(node) && !node.importClause) {
      const mod = node.moduleSpecifier.text
      if (mod.startsWith('.') && mod.endsWith('.mjs'))
        resolveFile(path.normalize(path.join(path.dirname(file), mod)), entry)
    }
  }
  function location(node) {
    const at = ast.getLineAndCharacterOfPosition(node.getStart())
    return prefix + file + ':' + (at.line + 1) + ':' + (at.character + 1)
  }
  function collect(node) {
    if (ts.isCallExpression(node) && node.arguments.length) {
      const callee = node.expression.getText()
      const argument = node.arguments[0]
      if (callee === 'test' || wrappers.has(callee)) {
        const needle = pattern(argument)
        if (needle === '.*') {
          if (ts.isIdentifier(argument)) {
            const parent = ts.findAncestor(node, ts.isFunctionDeclaration)
            if (parent?.parameters[0]?.name.getText() === argument.text)
              wrappers.set(parent.name.text, location(node))
          }
        } else {
          const at = location(node)
          sites.push({
            title: new RegExp('^' + needle + '$', 'u'),
            weight: needle.replaceAll('.*', '').length,
            location: { entry, source: at, registration: wrappers.get(callee) ?? at },
          })
        }
      }
    }
    ts.forEachChild(node, collect)
  }
  collect(ast)
}
for (const file of files) resolveFile(file, file)
// A broad loop such as 'terminal: ' + scenario can overlap a more specific
// literal. Prefer the most literal match and reject ties and unused declarations.
const used = new Set()
const cases = names.map((name) => {
  const hits = sites.filter((s) => s.title.test(name)).sort((a, b) => b.weight - a.weight)
  assert.ok(
    hits.length && hits[0].weight !== hits[1]?.weight,
    'Missing or ambiguous test declaration: ' + name,
  )
  used.add(hits[0])
  return hits[0].location
})
assert.equal(used.size, sites.length, 'A declared test did not run')
assert.deepEqual(new Set(cases.map((c) => c.entry)), new Set(files))
process.stdout.write(JSON.stringify(cases))
