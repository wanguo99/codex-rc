import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import config from '../vite.config.ts'

test('F24-137 Vue scope collisions reject distinct components only in production', () => {
  const vue = config.plugins.find((plugin) => plugin.name === 'vite:vue')
  const generate = vue.api.options.features.componentIdGenerator
  const first = 'src/FixtureFirst.vue'
  const second = 'src/FixtureSecond.vue'
  const development = (path) => 'dev:' + path
  assert.equal(generate(first, 'content', false, development), 'dev:' + first)
  assert.equal(generate(first, 'edit', false, development), 'dev:' + first)

  // Exercise the installed plugin's callback with a deterministic collision.
  const collide = () => '390ac10f'
  const id = generate(first, 'content', true, collide)
  assert.equal(generate(first, 'content', true, collide), id)
  assert.throws(
    () => generate(second, 'different', true, collide),
    /Vue scope collision: src\/FixtureFirst\.vue and src\/FixtureSecond\.vue/,
  )
  assert.equal(generate(second, 'different', false, development), 'dev:' + second)
})

async function json(path) {
  return JSON.parse(await readFile(new URL('../' + path, import.meta.url), 'utf8'))
}

test('F24-155 Vite and Terser use the exact versions pinned in the lockfile', async () => {
  const manifest = await json('package.json')
  const { packages } = await json('package-lock.json')
  for (const name of ['vite', 'terser']) {
    const version = manifest.devDependencies[name]
    assert.match(version, /^\d+\.\d+\.\d+$/)
    assert.equal(packages[''].devDependencies[name], version)
    const entry = packages['node_modules/' + name]
    assert.equal(entry.version, version)
    assert.equal(entry.resolved, `https://registry.npmjs.org/${name}/-/${name}-${version}.tgz`)
    assert.match(entry.integrity, /^sha512-[A-Za-z0-9+/]{86}==$/)
    assert.equal((await json(`node_modules/${name}/package.json`)).version, version)
  }
})
