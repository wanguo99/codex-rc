// Require the full SFTP and mixed-message round trip on both services.
import { createHash } from 'node:crypto'
import { existsSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { writeFile } from 'node:fs/promises'
import { fixture, narrow, pair } from './registry_fixture.mjs'
import { run, permit } from './attachment_pair.mjs'

const evidence = process.env.RC_FE11_NATIVE
delete process.env.RC_FE11_NATIVE
async function probe(page, writes, activate) {
  const staged = () => existsSync(join(dirname(evidence), 'upload.staged'))
  const id = await run(page, writes, activate, true, staged)
  const digest = createHash('sha256').update(id).digest('hex')
  await writeFile(evidence, digest, { flag: 'wx', mode: 0o600 })
}
await pair(() => fixture(narrow, probe, permit))
