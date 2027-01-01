import assert from 'node:assert/strict'
import { mkdtemp, mkdir, readFile, writeFile, readdir, symlink, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { gzipSync, brotliCompressSync } from 'node:zlib'
import test from 'node:test'
import { retainAssets } from '../scripts/retain-assets.mjs'

const oldName = 'old-session-abcdefgh.js'
const newName = 'current-session-abcdefgh.js'
const fontName = 'font-abcdefgh.woff2'
const text = Buffer.from('fixture old public chunk')

async function fixture(t) {
  const root = await mkdtemp(join(tmpdir(), 'rc-static-retention-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  const old = join(root, 'old', 'dist')
  const next = join(root, 'next', 'dist')
  for (const [dir, shell] of [
    [old, 'old shell'],
    [next, 'new shell'],
  ]) {
    await mkdir(join(dir, 'assets'), { recursive: true })
    await writeFile(join(dir, 'index.html'), shell)
    await writeFile(join(dir, 'sw.js'), shell)
    await writeFile(join(dir, 'assets', 'boot.js'), shell)
  }
  await writeFile(join(old, 'assets', oldName), text)
  await writeFile(join(old, 'assets', oldName + '.gz'), gzipSync(text))
  await writeFile(join(old, 'assets', oldName + '.br'), brotliCompressSync(text))
  await writeFile(join(old, 'assets', fontName), 'fixture font')
  await writeFile(join(old, 'assets', 'private.sqlite3'), 'not a public fingerprint')
  await writeFile(join(next, 'assets', newName), 'new code')
  return { old, next, manifest: join(root, 'next', '.static-asset-retention.json') }
}

test('preview is read-only, staging preserves hashed assets and their provenance on retry', async (t) => {
  const { old, next, manifest } = await fixture(t)
  const before = await readdir(join(next, 'assets'))
  const initial = await retainAssets(old, next)
  assert.equal(initial.readOnly, true)
  assert.equal(initial.build.length, 1)
  assert.deepEqual(
    initial.additions.map((v) => v.name),
    [fontName, oldName],
  )
  assert.deepEqual(await readdir(join(next, 'assets')), before)
  await assert.rejects(readFile(manifest), { code: 'ENOENT' })

  const result = await retainAssets(old, next, true)
  assert.equal(result.retained.length, 2)
  assert.equal(result.candidateBytes, text.length + 'fixture font'.length)
  for (const suffix of ['', '.gz', '.br'])
    assert.deepEqual(
      await readFile(join(next, 'assets', oldName + suffix)),
      await readFile(join(old, 'assets', oldName + suffix)),
    )
  assert.equal(await readFile(join(next, 'index.html'), 'utf8'), 'new shell')
  assert.equal(await readFile(join(next, 'assets', 'boot.js'), 'utf8'), 'new shell')
  assert.equal(await readFile(join(next, 'sw.js'), 'utf8'), 'new shell')
  await assert.rejects(readFile(join(next, 'assets', 'private.sqlite3')), { code: 'ENOENT' })
  const firstManifest = await readFile(manifest)
  const repeated = await retainAssets(old, next, true)
  assert.equal(repeated.additions.length, 0)
  assert.deepEqual(await readFile(manifest), firstManifest)
  assert.equal(await readFile(join(old, 'index.html'), 'utf8'), 'old shell')
})

test('fingerprint collisions and orphan encoded candidates fail before copying', async (t) => {
  const { old, next, manifest } = await fixture(t)
  await writeFile(join(old, 'assets', newName), 'different bytes')
  await assert.rejects(retainAssets(old, next, true), /Immutable asset content differs/)
  await assert.rejects(readFile(join(next, 'assets', oldName)), { code: 'ENOENT' })
  await assert.rejects(readFile(manifest), { code: 'ENOENT' })
  await rm(join(old, 'assets', newName))
  await writeFile(join(next, 'assets', oldName + '.gz'), 'orphan')
  await assert.rejects(retainAssets(old, next, true), /Unexpected encoded candidate/)
  await assert.rejects(readFile(join(next, 'assets', oldName)), { code: 'ENOENT' })
})

test('invalid compressed variants are omitted without changing the identity file', async (t) => {
  const { old, next } = await fixture(t)
  await writeFile(join(old, 'assets', oldName + '.gz'), gzipSync('different bytes'))
  await writeFile(join(old, 'assets', oldName + '.br'), 'malformed')
  await retainAssets(old, next, true)
  assert.deepEqual(await readFile(join(next, 'assets', oldName)), text)
  await assert.rejects(readFile(join(next, 'assets', oldName + '.gz')), { code: 'ENOENT' })
  await assert.rejects(readFile(join(next, 'assets', oldName + '.br')), { code: 'ENOENT' })
})

test('linked directories, linked fingerprint entries and stale manifests are rejected', async (t) => {
  const { old, next } = await fixture(t)
  const linked = join(old, 'assets', 'linked-abcdefgh.js')
  await symlink(join(next, 'assets', newName), linked)
  await assert.rejects(retainAssets(old, next), /Non-regular fingerprinted asset/)
  await rm(linked)
  await retainAssets(old, next, true)
  await writeFile(join(next, 'assets', oldName), 'mutated')
  await assert.rejects(retainAssets(old, next), /Manifest no longer matches/)
  const alias = join(next, 'alias')
  await symlink(old, alias, 'dir')
  await assert.rejects(retainAssets(alias, next), /Expected a real dist directory/)
})

test('a failed encoded-file read removes only the newly staged candidate files', async (t) => {
  const { old, next, manifest } = await fixture(t)
  // This unexpected sidecar is not a public regular file.
  await rm(join(old, 'assets', oldName + '.br'))
  await symlink(join(old, 'assets', oldName), join(old, 'assets', oldName + '.br'))
  const before = await readdir(join(next, 'assets'))
  await assert.rejects(retainAssets(old, next, true))
  assert.deepEqual(await readdir(join(next, 'assets')), before)
  await assert.rejects(readFile(manifest), { code: 'ENOENT' })
  assert.deepEqual(await readFile(join(old, 'assets', oldName)), text)
})

test('legacy manifests without shared provenance verify inherited records before exclusion', async (t) => {
  const { old, next } = await fixture(t)
  const { createHash } = await import('node:crypto')
  const digest = (value) => createHash('sha256').update(value).digest('hex')
  const prior = {
    format: 1,
    commit: 'a'.repeat(40),
    currentIndexSha256: digest('old shell'),
    retained: [{ name: oldName, bytes: text.length, sha256: digest(text) }],
  }
  const path = join(old, 'portable-release.json')
  await writeFile(path, JSON.stringify(prior))
  await writeFile(join(next, 'assets', fontName), 'fixture font')
  await assert.rejects(retainAssets(old, next, true, 'b'.repeat(40)), /identity mismatch/)
  await writeFile(path, JSON.stringify({ ...prior, retained: [...prior.retained, ...prior.retained] }))
  await assert.rejects(retainAssets(old, next, true, prior.commit), /asset mismatch/)
  await writeFile(path, JSON.stringify(prior))
  const result = await retainAssets(old, next, true, prior.commit)
  assert.equal(result.retained.length, 0)
  assert.deepEqual(
    result.shared.map((item) => item.name),
    [fontName],
  )
  assert.deepEqual(
    await readdir(join(next, 'assets')).then((files) => files.filter((name) => name.startsWith(oldName))),
    [],
  )
})

test('lazy terminal imports survive backend updates and expire after three distinct predecessors', async (t) => {
  const { createHash } = await import('node:crypto')
  const root = await mkdtemp(join(tmpdir(), 'rc-terminal-history-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  let previous
  const name = (id) => 'WorkspaceModal.vue_vue_type_script_setup_true_lang-' + id.repeat(8) + '.js'
  for (const [index, id] of [...'abbcccde'].entries()) {
    const dir = join(root, String(index), 'dist')
    await mkdir(join(dir, 'assets'), { recursive: true })
    await writeFile(join(dir, 'index.html'), id)
    await writeFile(join(dir, 'assets', name(id)), id)
    if (previous) {
      const { retained, shared, assetHistory } = await retainAssets(previous, dir, true, 'a'.repeat(40))
      const expected = { b: ['a'], c: ['a', 'b'], d: ['a', 'b', 'c'], e: ['b', 'c', 'd'] }[id]
      assert.deepEqual(
        retained.map((item) => item.name),
        expected.map(name),
      )
      await writeFile(
        join(dir, 'portable-release.json'),
        JSON.stringify({
          format: 1,
          commit: 'a'.repeat(40),
          retained,
          shared,
          assetHistory,
          currentIndexSha256: createHash('sha256').update(id).digest('hex'),
        }),
      )
    }
    previous = dir
  }
})

test('preload hints skip only already loaded static modules and keep cache identities distinct', async (t) => {
  const { build } = await import('vite')
  const { default: config } = await import('../vite.config.ts')
  const plugin = config.plugins.find((entry) => entry.name === 'codex-rc-skip-loaded-preloads')
  assert.ok(plugin)
  const root = await mkdtemp(join(tmpdir(), 'rc-preload-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  for (const [name, text] of Object.entries({
    'entry.js': "import { boot } from './boot.js'; window.boot=boot; window.openView=()=>import('./view.js')",
    'boot.js': "import { shared } from './shared.js'; export const boot=shared+1",
    'shared.js': 'export const shared=Math.random()',
    'view.js':
      "import { shared } from './shared.js'; import { extra } from './extra.js'; import './panel.css'; export const view=extra+shared",
    'extra.js': 'export const extra=Math.random()',
    'panel.css': '.test { color: red }',
  }))
    await writeFile(join(root, name), text)
  async function compile(plugins) {
    const { output } = await build({
      configFile: false,
      root,
      publicDir: false,
      logLevel: 'silent',
      plugins,
      build: {
        write: false,
        rollupOptions: {
          input: join(root, 'entry.js'),
          output: {
            onlyExplicitManualChunks: true,
            manualChunks: {
              boot: [join(root, 'boot.js')],
              shared: [join(root, 'shared.js')],
              extra: [join(root, 'extra.js')],
            },
          },
        },
      },
    })
    const chunk = (name) => output.find((item) => item.type === 'chunk' && item.name === name)
    const entry = chunk('entry')
    const shared = chunk('shared')
    // The common JS module still appears in both static import lists.
    assert.ok(chunk('boot').imports.includes(shared.fileName))
    assert.ok(chunk('view').imports.includes(shared.fileName))
    assert.deepEqual(entry.dynamicImports, [chunk('view').fileName])
    for (const item of [chunk('view'), chunk('extra'), output.find((item) => item.fileName.endsWith('.css'))])
      assert.ok(entry.code.includes(item.fileName), item.fileName)
    return { entry, shared }
  }
  const previous = await compile([])
  const current = await compile([plugin])
  assert.equal(previous.shared.fileName, current.shared.fileName)
  assert.ok(previous.entry.code.includes(previous.shared.fileName))
  assert.ok(!current.entry.code.includes(current.shared.fileName))
  assert.notEqual(previous.entry.fileName, current.entry.fileName)

  const resolve = plugin.config().build.modulePreload.resolveDependencies
  const list = [current.shared.fileName, 'assets/new.js', 'assets/styles.css']
  assert.deepEqual(
    resolve('view.js', list, { hostType: 'js', hostId: current.entry.fileName }),
    list.slice(1),
  )
  assert.deepEqual(resolve('view.js', list, { hostType: 'js', hostId: 'unknown.js' }), list)
  assert.deepEqual(resolve('view.js', list, { hostType: 'html', hostId: current.entry.fileName }), list)
})
