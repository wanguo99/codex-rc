// Used only in an isolated copy of proof-late-sync. Keep its fake clocks,
// call recorder and assertion lines. Execute the actual workspace wiring
// and extracted composables in that same clock and document context.
import { existsSync, readFileSync } from 'node:fs'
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

const navigation = 'features/navigation/useWorkspaceNavigation.ts'
const fromNavigation = existsSync(join(root, 'src', navigation))
const outgoing = 'features/operations/outgoingMessages.ts'
const fromPreviews = existsSync(join(root, 'src', outgoing))
const separateVisibility = descriptor.scriptSetup.content.includes('const chatVisible =')
const lifetime = 'workspace/runtime/workspaceLifetime.ts'
const hasLifetime = existsSync(join(root, 'src', lifetime))
const setup = [
  ...(fromNavigation
    ? [
        extract('shared/browser/media.ts', ['media']),
        extract(navigation, ['useWorkspaceNavigation']),
        extract('', ['observeLayout']),
      ]
    : []),
  extract('domain/scope.ts', ['sessionKey', 'sessionRefKey']),
  ...(separateVisibility ? [extract('', ['chatVisible'])] : []),
  ...(fromPreviews
    ? [
        'const rowKey = sessionRefKey',
        extract(outgoing, ['useOutgoingMessages']),
        ...(descriptor.scriptSetup.content.includes('const activeReader =')
          ? [extract('', ['activeSelection', 'activeReader'])]
          : []),
        extract('', ['previews', 'retainOutgoing']),
      ]
    : []),
  ...(hasLifetime
    ? [extract(lifetime, ['useWorkspaceLifetime']), extract('', ['showToast']), "showToast('synthetic')"]
    : []),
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
    ...(hasLifetime ? [] : ['pollWorkspace', 'releaseWorkspace']),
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
  if (fromNavigation) {
    context.layoutMedia.matches = false
    context.window.matchMedia = () => context.layoutMedia
  }
  if (hasLifetime) {
    const schedule = context.window.setTimeout
    context.window.setTimeout = (_, ms) => {
      context.window.setTimeout = schedule
      assert.equal(ms, 2400)
      return context.toastTimer
    }
  }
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
    commands: {
      ...context.commands,
      invalidateControl() {
        context.commands.control.value = null
      },
    },
    positions: { retry: nothing },
    shallowRef: vue.shallowRef,
    observeViewport(update) {
      const stop = context.observeViewport(update)
      return () => stop()
    },
    ref,
    computed,
    watch,
    selected: ref(context.selected.value),
    ...(fromNavigation
      ? {
          workspaceViewport: () => ({ ...context.viewportFrame, schedule: context.updateViewport }),
          dismissOpenSession: nothing,
        }
      : { mobile: ref(false), mobileChat: ref(true) }),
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
  if (fromPreviews) {
    Object.assign(bindings.reader, {
      selected: bindings.selected,
      transcript: ref(null),
      chat: ref(null),
      inputVerified: ref(false),
      held: ref(false),
    })
  }
  const run = compileFunction(
    'return (() => {\n' +
      js +
      '\nreturn {outgoing, runtime, probing, streamIssue, liveActivity, toggleExecution}})()',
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
