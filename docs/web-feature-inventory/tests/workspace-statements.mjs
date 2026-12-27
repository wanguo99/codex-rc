import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { assert, load, root } from './harness.mjs'

// Keep the real top-level statements, including the bodies of both lifecycle hooks.
// Never bind a test to absolute SFC line numbers. Missing or ambiguous names fail here.
const ts = load('typescript')
const source = readFileSync(join(root, 'src/workspace/SessionWorkspace.vue'), 'utf8')
const parsed = load('vue/compiler-sfc').parse(source)
assert.deepEqual(parsed.errors, [])
const setup = ts.createSourceFile(
  'setup.ts',
  parsed.descriptor.scriptSetup.content,
  ts.ScriptTarget.Latest,
  true,
)
assert.equal(setup.parseDiagnostics.length, 0)
const statements = setup.statements.map((node) => {
  let name
  if (ts.isFunctionDeclaration(node)) name = node.name.text
  if (ts.isVariableStatement(node) && node.declarationList.declarations.length === 1)
    name = node.declarationList.declarations[0].name.getText(setup)
  if (ts.isExpressionStatement(node) && ts.isCallExpression(node.expression))
    name = node.expression.expression.getText(setup)
  return { name, text: node.getText(setup) }
})

export function workspaceSync() {
  const names = [
    'refreshTimer',
    'refreshDue',
    'lastRefreshStarted',
    'LIVE_WORKSPACE_REFRESH_MS',
    'LIVE_REFRESH_PER_TARGET_MS',
    'interval',
    'stream',
    'schedule',
    'missedRefresh',
    'scheduleRefresh',
    'verifyForeground',
    'event',
    'onMounted',
    'onBeforeUnmount',
  ]
  const chosen = statements.filter((s) => names.includes(s.name))
  assert.deepEqual(
    chosen.map((s) => s.name),
    names,
  )
  return chosen.map((s) => s.text).join('\n')
}

export function controlWatcher() {
  const watchers = statements.filter(
    (s) =>
      s.name === 'watch' &&
      s.text.includes('sessionSyncing.value') &&
      s.text.includes('version.catalogRevision') &&
      s.text.includes('commands.refresh(true)'),
  )
  assert.equal(watchers.length, 1)
  return watchers[0].text
}
