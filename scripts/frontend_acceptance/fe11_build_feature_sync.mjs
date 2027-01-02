// Freeze the synchronous editor and large-asset compressor independently of the earlier lazy build.
import assert from 'node:assert/strict'
import { readFile, readdir } from 'node:fs/promises'
import { createRequire } from 'node:module'
import test from 'node:test'
import { gunzipSync, gzipSync } from 'node:zlib'
import { loadGroups } from '../../frontend/scripts/build-dependencies.mjs'

const front = new URL('../../frontend/', import.meta.url)
const files = new URL('dist/assets/', front)
const names = (await readdir(files)).filter((name) => /\.(js|css)$/.test(name))

test('F24-138 preferences and question controls ship with the workspace but stay out of login', async () => {
  const chunks = JSON.parse(await readFile(new URL('.vite/budget-graph.json', front), 'utf8'))
  const assets = new Map(names.map((name) => ['assets/' + name, {}]))
  const { collect, login, incremental } = loadGroups(chunks, assets)
  const preferences = collect(['sessionPreferences'])
  assert.ok(preferences.size && preferences.isSubsetOf(incremental))
  assert.ok(preferences.isDisjointFrom(login))
  assert.equal(
    chunks.some((chunk) => chunk.name === 'QuestionEditor'),
    false,
  )
  const editors = []
  for (const name of names.filter((name) => name.endsWith('.js'))) {
    const code = await readFile(new URL(name, files), 'utf8')
    if (code.includes('question-choice-group') && code.includes('question-list'))
      editors.push('assets/' + name)
  }
  assert.equal(editors.length, 1)
  assert.ok(incremental.has(editors[0]))
  assert.ok(!login.has(editors[0]))
})

test('F24-098 large assets use the smallest validated gzip candidate', async () => {
  const require = createRequire(new URL('package.json', front))
  const { gzipAsync } = require('@gfx/zopfli')
  let saved = 0
  for (const name of names) {
    const raw = await readFile(new URL(name, files))
    if (raw.length < 128 * 1024) continue
    const sizes = [6, 7, 9].map((memLevel) => gzipSync(raw, { level: 8, memLevel }).length)
    const reference = Math.min(gzipSync(raw, { level: 9 }).length, ...sizes)
    const candidate = await gzipAsync(raw, { numiterations: 3 })
    const actual = await readFile(new URL(name + '.gz', files))
    assert.ok(gunzipSync(candidate).equals(raw), name)
    assert.ok(gunzipSync(actual).equals(raw), name)
    assert.equal(actual.length, Math.min(reference, candidate.length), name)
    if (candidate.length < reference) assert.ok(actual.equals(candidate), name)
    saved += reference - actual.length
  }
  assert.ok(saved > 0)
})
