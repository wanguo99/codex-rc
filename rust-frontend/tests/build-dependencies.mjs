import assert from 'node:assert/strict'
import { test } from 'node:test'
import { loadGroups } from '../scripts/build-dependencies.mjs'

function fixture() {
  const chunks = [
    ['index', 'entry.js'],
    ['startApp', 'start.js', ['runtime.js']],
    ['RcApp', 'login.js', ['runtime.js']],
    ['runtime', 'runtime.js'],
    [
      'SessionWorkspace',
      'private.js',
      ['runtime.js', 'one.js', 'two.js', 'three.js', 'extra.js'],
      ['styles.css'],
    ],
    ['composerStatus', 'one.js'],
    ['transcriptStore', 'two.js', ['extra.js']],
    ['terminalControls', 'three.js'],
    ['extracted', 'extra.js', ['shared.js'], ['extra.css']],
    ['shared', 'shared.js', ['extra.js'], ['styles.css']],
    ['lazy', 'lazy.js'],
  ].map(([name, file, imports = [], css = []]) => ({
    name,
    file,
    imports,
    css,
    entry: name === 'index',
    dynamic: name === 'SessionWorkspace' || name === 'lazy',
  }))
  const sizes = new Map(
    ['assets/boot.js', 'assets/theme-bootstrap-new.js', ...chunks.flatMap((c) => [c.file, ...c.css])].map(
      (file) => [file, { raw: 100, wire: 50 }],
    ),
  )
  return { chunks, sizes }
}

test('logical groups count renamed files, transitive splits and shared styles exactly once', () => {
  const { chunks, sizes } = fixture()
  const { incremental, startup, login, measure, controllers } = loadGroups(chunks, sizes)
  assert.deepEqual(startup, new Set(['assets/boot.js', 'assets/theme-bootstrap-new.js', 'entry.js']))
  assert.deepEqual(login.difference(startup), new Set(['start.js', 'runtime.js', 'login.js']))
  assert.deepEqual(
    incremental,
    new Set([
      'private.js',
      'one.js',
      'two.js',
      'three.js',
      'extra.js',
      'shared.js',
      'styles.css',
      'extra.css',
    ]),
  )
  assert.equal(measure(incremental), 400)
  assert.equal(measure(incremental.difference(controllers), 'raw'), 600)
})

test('login must not synchronously import even a transitive private workspace controller', () => {
  const { chunks, sizes } = fixture()
  chunks.find((c) => c.name === 'runtime').imports.push('two.js')
  assert.throws(() => loadGroups(chunks, sizes), /Login eagerly imports/)
})

test('fail closed when clean output and dependency graph disagree', () => {
  const { chunks, sizes } = fixture()
  sizes.set('untracked.js', { raw: 5, wire: 3 })
  assert.throws(() => loadGroups(chunks, sizes), /Unmapped resource/)
  sizes.delete('untracked.js')
  sizes.delete('extra.css')
  assert.throws(() => loadGroups(chunks, sizes), /Missing built resource/)
})

test('large application chunks share frequent keys without changing member access semantics', async () => {
  const config = (await import('../vite.config.ts')).default
  const plugin = config.plugins.find((item) => item.name === 'codex-rc-share-property-keys')
  const { fileURLToPath } = await import('node:url')
  const chunk = { moduleIds: [fileURLToPath(new URL('../src/example.ts', import.meta.url))] }
  const render = (code) => plugin.renderChunk(code, chunk, {})
  const source = `
    export default function run() {
      let count = 0, calls = 0
      const ref = { get value() { calls++; return count }, set value(n) { count = n } }
      const nested = { value: ref }
      ${'nested.value.value++;'.repeat(130)}
      const copy = ref.value
      class Private {
        #target = 17
        read() { return this.#target }
      }
      const target = { threadId: 0, count: 0, request() { this.count++ } }
      const event = { value: { target } }
      ${'event.value.target.threadId++;event.value.target.request();'.repeat(128)}
      const result = [target.threadId, target.count, new Private().read()]
      const method = { a: 2, value() { return this.a } }
      const absent = null
      return [...result, copy, count, calls, method.value(), absent?.value, ".value", /[.]value/.test(".value")]
    }
  `
  const transformed = await render(source)
  assert.ok(transformed.includes('absent?.value'))
  assert.ok(transformed.includes('this.#target'))
  assert.ok(transformed.includes('"target"'))
  assert.ok(transformed.includes('"threadId"'))
  assert.ok(transformed.includes('"request"'))
  assert.ok(!transformed.includes('event.value.target'))
  assert.ok(transformed.includes('".value"'))
  const { minify } = await import('terser')
  const options = { ...config.build.terserOptions }
  delete options.maxWorkers
  const compile = async (code) => {
    const result = await minify(code, options)
    const module = await import('data:text/javascript;base64,' + Buffer.from(result.code).toString('base64'))
    return { size: result.code.length, run: module.default }
  }
  const before = await compile(source)
  const after = await compile(transformed)
  assert.deepEqual(before.run(), [128, 128, 17, 130, 130, 131, 2, undefined, '.value', true])
  assert.deepEqual(after.run(), before.run())
  assert.ok(after.size < before.size)
  // Exercise the workspace keys together, including getter counts, optional
  // chains and a cancellation during a read. The API wire keys are unchanged.
  const workspace = `
    export default function run() {
      let reads = 0
      const session = {
        value: 0, thread: { content: 'draft', status: 'draft', disabled: false },
        scope: { epoch: 3 }, state: 'pending',
        signal: { get aborted() { return ++reads > 50 } }
      }
      ${`if (!session.signal.aborted && !session.thread.disabled &&
              session.thread.content === session.thread.status && session.state === 'pending')
             session.value += session.scope.epoch;
      `.repeat(80)}
      return [reads, session.value, session?.scope.epoch, session.thread?.content, JSON.stringify(session.thread)]
    }
  `
  const packed = await render(workspace)
  for (const key of [
    'scope',
    'epoch',
    'thread',
    'signal',
    'aborted',
    'status',
    'disabled',
    'content',
    'state',
  ])
    assert.ok(packed.includes(JSON.stringify(key)), key)
  assert.ok(packed.includes('session?.scope') && packed.includes('?.content'))
  const original = await compile(workspace)
  const minified = await compile(packed)
  assert.deepEqual(original.run(), [
    80,
    150,
    3,
    'draft',
    '{"content":"draft","status":"draft","disabled":false}',
  ])
  assert.deepEqual(minified.run(), original.run())
  assert.ok(minified.size < original.size)
  // Text parsing calls must retain their receiver, UTF-16 units and order.
  const parsing = `
    export default function run() {
      let calls = 0, bytes = 0
      const input = {
        value: 'A行🌕',
        get length() { calls++; return this.value.length },
        charCodeAt(i) { return this.value.charCodeAt(i) },
      }
      ${'bytes += input.charCodeAt(input.value.length - input.length);'.repeat(64)}
      return [bytes, calls, input.charCodeAt(1), input.length, input.value?.length]
    }
  `
  const encoded = await render(parsing)
  assert.ok(encoded.includes('"length"') && encoded.includes('"charCodeAt"'))
  assert.ok(encoded.includes('?.length'))
  const reference = await compile(parsing)
  const optimized = await compile(encoded)
  assert.deepEqual(reference.run(), [64 * 65, 64, '行'.charCodeAt(0), 4, 4])
  assert.deepEqual(optimized.run(), reference.run())
  assert.ok(optimized.size < reference.size)
  // Names outside the original list must behave identically for a proxy,
  // method call, inherited setter, post-increment and destructuring assignment.
  const updates = `
    export default function run() {
      const access = []
      class Parent {
        get orderedPreference() { return this.n }
        set orderedPreference(next) { this.n = next }
        updatePreference(step) { this.orderedPreference += step }
      }
      const obj = new Parent()
      obj.n = 0
      const view = new Proxy(obj, {
        get(target, key, receiver) {
          access.push(String(key))
          return Reflect.get(target, key, receiver)
        }
      })
      const counter = { value: 1 }
      ${'view.updatePreference(counter.value); view.orderedPreference += counter.value - 1; view.orderedPreference++;'.repeat(12)}
      ;({ next: view.orderedPreference } = { next: view.orderedPreference + 1 })
      return [view.orderedPreference, obj.n, counter.value, access]
    }
  `
  const shared = await render(updates)
  assert.ok(shared.includes('"orderedPreference"') && shared.includes('"updatePreference"'))
  const unshared = await compile(updates)
  const compacted = await compile(shared)
  assert.deepEqual(unshared.run().slice(0, 3), [25, 25, 1])
  assert.deepEqual(compacted.run(), unshared.run())
  // Check the long-key threshold separately. Five uses, a string and an
  // optional read must not count as six plain property accesses.
  const longKeys = `
    export default function run() {
      const record = { value: 1, terminalRestricted: false, configRevision: 3 }
      const result = []
      ${'result.push(record.value);'.repeat(24)}
      ${'result.push(record.configRevision++);'.repeat(5)}
      ${'result.push(record.terminalRestricted = !record.terminalRestricted);'.repeat(3)}
      return [...result, record?.configRevision, '.configRevision']
    }
  `
  const sharedLong = await render(longKeys)
  assert.ok(sharedLong.includes('"terminalRestricted"'))
  assert.ok(!sharedLong.includes('"configRevision"'))
  assert.equal(sharedLong.match(/\.configRevision\+\+/g).length, 5)
  assert.ok(sharedLong.includes('?.configRevision'))
  const originalLong = await compile(longKeys)
  const smallerLong = await compile(sharedLong)
  assert.deepEqual(smallerLong.run(), originalLong.run())
  assert.deepEqual(smallerLong.run().slice(-10), [3, 4, 5, 6, 7, true, false, true, 8, '.configRevision'])
  assert.ok(smallerLong.size < originalLong.size)
  // Non-reactive chunks can also benefit from repeated ordinary reads.
  const renderText = `
    export default function run() {
      const element = { textContent: 'x' }
      ${"element.textContent += 'y';".repeat(32)}
      return element.textContent
    }
  `
  const reused = await render(renderText)
  assert.ok(reused.includes('"textContent"'))
  const plain = await compile(renderText)
  const optimizedText = await compile(reused)
  assert.equal(optimizedText.run(), plain.run())
  assert.ok(optimizedText.size < plain.size)
  assert.equal(await render('const local = ref.value'), undefined)
  assert.equal(await render('ref?.value;'.repeat(300)), undefined)
  assert.equal(await plugin.renderChunk(source, { moduleIds: ['third-party'] }, {}), undefined)
  assert.equal(await plugin.renderChunk(source, chunk, { sourcemap: true }), undefined)
  await assert.rejects(render('const __rcPropertyKey = 1;' + source), /Reserved property key/)
})
