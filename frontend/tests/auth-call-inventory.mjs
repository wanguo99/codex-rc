// AUTH-P0: inventory the existing network identity call sites without permitting
// a new, scattered dependency. This is a migration guard, not authorization.
import assert from 'node:assert/strict'
import { readdir, readFile } from 'node:fs/promises'
import { dirname, join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'
import { parse } from 'vue/compiler-sfc'

const root = fileURLToPath(new URL('../src/', import.meta.url))
const baseline = join(dirname(fileURLToPath(import.meta.url)), 'fixtures/auth-call-budget.json')
const inventory = Object.create(null)

function enclosing(node) {
  for (let parent = node.parent; parent; parent = parent.parent) {
    if ((ts.isFunctionDeclaration(parent) || ts.isMethodDeclaration(parent)) && parent.name)
      return parent.name.getText()
    if (
      (ts.isArrowFunction(parent) || ts.isFunctionExpression(parent)) &&
      ts.isVariableDeclaration(parent.parent)
    )
      return parent.parent.name.getText()
    if (
      (ts.isArrowFunction(parent) || ts.isFunctionExpression(parent)) &&
      ts.isPropertyAssignment(parent.parent)
    )
      return parent.parent.name.getText()
  }
  return '<module>'
}
async function scan(directory) {
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name)
    if (entry.isDirectory()) {
      await scan(path)
      continue
    }
    if (!/\.(ts|vue)$/.test(path) || path.endsWith('generated-central-api.ts')) continue
    const source = await readFile(path, 'utf8')
    const parts = path.endsWith('.vue')
      ? (() => {
          const parsed = parse(source, { filename: path })
          assert.equal(parsed.errors.length, 0, path)
          return [parsed.descriptor.script?.content, parsed.descriptor.scriptSetup?.content].filter(Boolean)
        })()
      : [source]
    for (const content of parts) {
      const file = ts.createSourceFile(path + '.ts', content, ts.ScriptTarget.Latest, true)
      function add(node, type) {
        const key = [relative(root, path), enclosing(node), type].join(' :: ')
        inventory[key] = (inventory[key] ?? 0) + 1
      }
      function walk(node) {
        if (ts.isCallExpression(node)) {
          const callee = node.expression.getText(file)
          if (/(?:^|\.)identity$/.test(callee)) add(node, 'identity-call')
          else if (callee === 'props.revalidateRecovery') add(node, 'recovery-call')
          else if (/(?:^|\.)verifySensitive$/.test(callee) || callee === 'verifyClipboard')
            add(node, 'sensitive-recheck')
          else if (/^authSession\.(restore|recover|login)$/.test(callee)) add(node, 'public-auth-call')
          else if (
            [
              'verified',
              'props.verify',
              'verifyCentral',
              'props.verifyIdentity',
              'authSession.verify',
            ].includes(callee)
          )
            add(node, 'legacy-verify-call')
        }
        // Include direct session endpoint and the conditional logout/session
        // endpoint. A declaration or exemption is not a network call.
        if (
          ts.isStringLiteral(node) &&
          (/\/auth\/session(?:\?|$)/.test(node.text) || node.text === '/api/v2/auth/')
        )
          add(node, 'session-route-reference')
        ts.forEachChild(node, walk)
      }
      walk(file)
    }
  }
}
await scan(root)
const actual = Object.fromEntries(Object.entries(inventory).sort(([a], [b]) => a.localeCompare(b, 'en')))
if (process.argv.includes('--inventory')) console.log(JSON.stringify(actual, null, 2))
else {
  const allowed = JSON.parse(await readFile(baseline, 'utf8'))
  for (const [site, count] of Object.entries(actual))
    assert.ok(count <= (allowed[site] ?? 0), 'New or expanded identity call site: ' + site)
  const total = Object.values(actual).reduce((sum, count) => sum + count, 0)
  console.log(
    'PASS identity migration budget: ' +
      total +
      ' calls/references in ' +
      Object.keys(actual).length +
      ' sites',
  )
}
