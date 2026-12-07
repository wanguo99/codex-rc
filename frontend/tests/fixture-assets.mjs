import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, mkdir, writeFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createFixtureAssetServer } from './workspace/fixture-assets.mjs'

test('workspace static fixture snapshots a single build even if files change later', async () => {
  const root = await mkdtemp(join(tmpdir(), 'rc-assets-fixture-'))
  let server
  try {
    await mkdir(join(root, 'assets'))
    await writeFile(join(root, 'index.html'), '<html>fixture</html>')
    const asset = join(root, 'assets', 'fixture.js')
    await writeFile(asset, 'first')
    server = await createFixtureAssetServer(root)
    await writeFile(asset, 'different build')
    const response = await fetch(server.origin + '/assets/fixture.js')
    assert.equal(response.headers.get('content-type'), 'application/javascript')
    assert.equal(await response.text(), 'first')
    assert.equal(await (await fetch(server.origin + '/central/')).text(), '<html>fixture</html>')
    assert.equal((await fetch(server.origin + '/missing')).status, 404)
  } finally {
    try {
      await server?.close()
    } finally {
      await rm(root, { recursive: true, force: true })
    }
  }
})
