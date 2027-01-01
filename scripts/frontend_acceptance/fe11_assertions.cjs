// Parse the test code. Text in comments or strings is never a call-site match.
const fs = require('node:fs')
const ts = require(require.resolve('typescript', { paths: [process.cwd()] }))
const crypto = require('node:crypto')
const names = new Set([
  'ok',
  'equal',
  'strictEqual',
  'deepEqual',
  'deepStrictEqual',
  'match',
  'doesNotMatch',
  'notEqual',
  'notStrictEqual',
  'notDeepEqual',
  'notDeepStrictEqual',
  'throws',
  'doesNotThrow',
  'ifError',
  'partialDeepStrictEqual',
  'rejects',
  'doesNotReject',
])
function assertions(text) {
  const source = ts.createSourceFile('suite.mjs', text, ts.ScriptTarget.Latest, false, ts.ScriptKind.JS)
  if (source.parseDiagnostics.length) throw new Error('Cannot parse test source')
  const lines = {}
  function visit(node) {
    if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
      const fn = node.expression
      if (ts.isIdentifier(fn.expression) && fn.expression.text === 'assert' && names.has(fn.name.text)) {
        const n = source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1
        // The runtime only stores a line, so two possible calls on it are ambiguous.
        lines[n] = n in lines ? null : crypto.createHash('sha256').update(node.getText(source)).digest('hex')
      }
    }
    ts.forEachChild(node, visit)
  }
  visit(source)
  return lines
}
const inputs = JSON.parse(fs.readFileSync(0, 'utf8'))
process.stdout.write(JSON.stringify(inputs.map(assertions)))
