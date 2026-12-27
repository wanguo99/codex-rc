// Used only in an isolated copy of proof-late-sync. Keep its fake clocks,
// call recorder and assertion lines. Execute the actual workspace wiring
// and extracted composables in that same clock and document context.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { compileFunction } from 'node:vm'
import { assert, load, root } from './harness.mjs'

const ts = load('typescript')
const vue = load('vue')
const source = (path) => readFileSync(join(root, 'src', path), 'utf8')
const { descriptor, errors } = load('vue/compiler-sfc').parse(source('workspace/SessionWorkspace.vue'))
assert.deepEqual(errors, [])

function statements(name, text) {
  const file = ts.createSourceFile(name, text, ts.ScriptTarget.Latest, true)
  assert.deepEqual(file.parseDiagnostics, [])
  return file.statements.map((node) => {
    const names = []
    if (ts.isFunctionDeclaration(node)) names.push(node.name.text)
    if (ts.isVariableStatement(node)) {
      for (const { name } of node.declarationList.declarations)
        if (ts.isIdentifier(name)) names.push(name.text)
        else for (const field of name.elements) names.push(field.name.getText(file))
    }
    if (ts.isExpressionStatement(node) && ts.isCallExpression(node.expression))
      names.push(node.expression.expression.getText(file))
    return { names, body: node.getText(file) }
  })
}

function extract(path, names) {
  const text = path ? source(path) : descriptor.scriptSetup.content
  const items = statements(path || 'setup.ts', text)
  return names
    .map((name) => {
      const matches = items.filter((item) => item.names.includes(name))
      assert.equal(matches.length, 1, 'Missing or ambiguous ' + name)
      return matches[0].body.replace(/^export /, '')
    })
    .join('\n')
}

const setup = [
  extract('domain/scope.ts', ['sessionKey', 'sessionRefKey']),
  extract('application/runtime/useEnvironmentRuntime.ts', ['useEnvironmentRuntime']),
  extract('application/runtime/useWorkspaceRuntime.ts', ['useWorkspaceRuntime']),
  extract('application/runtime/useWorkspaceRecovery.ts', ['useWorkspaceRecovery']),
  extract('application/realtime/useTranscriptSubscription.ts', ['useTranscriptSubscription']),
  extract('application/realtime/useWorkspaceRealtime.ts', ['useWorkspaceRealtime']),
  'const environment = useEnvironmentRuntime(props, () => {}); environment.environments.value = environments.value',
  extract('', [
    'runtime',
    'refresh',
    'recovery',
    'streamIssue',
    'transcriptSubscription',
    'liveActivity',
    'realtime',
    'mountWorkspace',
    'pollWorkspace',
    'releaseWorkspace',
    'onMounted',
    'onBeforeUnmount',
  ]),
].join('\n')
const js = ts.transpileModule(setup, {
  compilerOptions: { target: ts.ScriptTarget.ES2022 },
}).outputText
export function bindRuntime(t, context, events) {
  const { ref, computed, watch, effectScope } = vue
  const scope = effectScope()
  let event,
    hold = false
  const nothing = () => {}
  const add = (key, fn, { signal }) => {
    events.set(key, fn)
    signal.addEventListener('abort', () => events.delete(key), { once: true })
  }
  context.window.addEventListener = context.layoutMedia.addEventListener = add
  const { adapter } = context.props
  adapter.recovery = {
    observeReads(signal, lost, restored) {
      add('lost', lost, { signal })
      add('restored', restored, { signal })
    },
  }
  const subscribe = adapter.subscribe
  adapter.subscribe = () => ({
    ...subscribe(),
    selectTranscript(_scope, _activity, force) {
      if (force) context.syncLiveSelection(true)
    },
  })
  const bindings = {
    ...context,
    observeViewport(update) {
      const stop = context.observeViewport(update)
      return () => stop()
    },
    ref,
    computed,
    watch,
    selected: ref(context.selected.value),
    mobile: ref(false),
    mobileChat: ref(true),
    archived: ref(false),
    report(err) {
      throw err
    },
    pausePaginationForRefresh: nothing,
    finishPaginationRefresh: nothing,
    readWorkspace(signal) {
      context.refresh()
      if (!hold) return true
      return new Promise((resolve) =>
        signal.addEventListener(
          'abort',
          () => {
            context.refreshScope.abort()
            resolve(false)
          },
          { once: true },
        ),
      )
    },
    createWorkspaceEventHandler(options) {
      event = options
      return nothing
    },
  }
  const run = compileFunction(
    'return (() => {\n' + js + '\nreturn {runtime, probing, streamIssue, liveActivity, toggleExecution}})()',
    Object.keys(bindings),
  )
  const state = scope.run(() => run(...Object.values(bindings)))
  Object.assign(context, state, { selected: bindings.selected })
  t.after(() => {
    state.runtime.stop()
    scope.stop()
  })
  return {
    event,
    touch: state.runtime.refresh,
    holdRead() {
      hold = true
      void state.runtime.refresh()
    },
  }
}
