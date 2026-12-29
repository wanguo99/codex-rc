// Supplemental graph checks after the sync to 9b68fa97. Keep the earlier probe reproducible.
import assert from 'node:assert/strict'
import { readFile, readdir } from 'node:fs/promises'
import test from 'node:test'
import { loadGroups } from '../../frontend/scripts/build-dependencies.mjs'

test('F24-138 session preferences load with the workspace and the question editor is lazy', async () => {
  const front = new URL('../../frontend/', import.meta.url)
  const chunks = JSON.parse(await readFile(new URL('.vite/budget-graph.json', front), 'utf8'))
  const names = await readdir(new URL('dist/assets/', front))
  const assets = new Map(
    names.filter((name) => /\.(js|css)$/.test(name)).map((name) => ['assets/' + name, {}]),
  )
  const { collect, login, incremental } = loadGroups(chunks, assets)
  const preferences = collect(['sessionPreferences'])
  const editor = collect(['QuestionEditor'])
  assert.ok(preferences.size && preferences.isSubsetOf(incremental))
  assert.ok(preferences.isDisjointFrom(login))
  assert.ok(chunks.some((chunk) => chunk.name === 'QuestionEditor' && chunk.dynamic && !chunk.entry))
  assert.ok(editor.size && editor.isDisjointFrom(login))
  assert.ok(editor.isDisjointFrom(incremental))
})
