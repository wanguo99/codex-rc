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
