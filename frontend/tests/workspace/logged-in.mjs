import assert from 'node:assert/strict'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

export async function loggedIn(run) {
  await withWorkspaceFixture(async (context) => {
    await loginWorkspace(context)
    await run(context)
    assert.equal(context.controls.mostSockets, 1)
  })
}
