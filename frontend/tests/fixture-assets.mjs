import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, mkdir, readFile, writeFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createFixtureAssetServer } from './workspace/fixture-assets.mjs'
import { fixtureDeployment } from './fixture-deployment.mjs'

test('the browser fixture serves the complete default deployment from the v2 contract', async () => {
  const source = await readFile(new URL('../../docs/api-v2.json', import.meta.url), 'utf8')
  const { DeploymentView, MessageLimits } = JSON.parse(source).components.schemas
  const defaults = Object.entries(MessageLimits.properties).map(([key, field]) => [key, field.default])
  const deployment = fixtureDeployment()
  assert.deepEqual(Object.keys(deployment).sort(), Object.keys(DeploymentView.properties).sort())
  assert.deepEqual(deployment, {
    apiVersion: DeploymentView.properties.apiVersion.const,
    sshTerminal: DeploymentView.properties.sshTerminal.default,
    coreSessionsOnly: DeploymentView.properties.coreSessionsOnly.default,
    messageLimits: Object.fromEntries(defaults),
  })
})

test('upload fixture reads raw binary at the receiver without decoding it as UTF-8', async (t) => {
  const root = await mkdtemp(join(tmpdir(), 'rc-binary-fixture-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  await writeFile(join(root, 'index.html'), '<html>fixture</html>')
  const server = await createFixtureAssetServer(root)
  t.after(() => server.close())
  let received
  server.serveApi(async (route) => {
    received = route.request()
    await route.fulfill({ status: 201, json: {} })
  })
  const file = Buffer.from([0, 0xa5, 0xff, 0x80, 0x0a])
  const response = await fetch(server.origin + '/api/project-files', {
    method: 'POST',
    headers: { 'X-RC-File-Name': 'fixture.zip' },
    body: file,
  })
  assert.equal(response.status, 201)
  assert.equal(received.method(), 'POST')
  assert.equal(received.headers()['x-rc-file-name'], 'fixture.zip')
  assert.ok(received.postDataBuffer().equals(file))
})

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
    for (const path of ['/', '/login', '/central/', '/central/login'])
      assert.equal(await (await fetch(server.origin + path)).text(), '<html>fixture</html>')
    assert.equal((await fetch(server.origin + '/central/assets/fixture.js')).status, 404)
    assert.equal((await fetch(server.origin + '/missing')).status, 404)
  } finally {
    try {
      await server?.close()
    } finally {
      await rm(root, { recursive: true, force: true })
    }
  }
})
