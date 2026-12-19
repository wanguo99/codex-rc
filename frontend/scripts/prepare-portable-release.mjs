import { createHash } from 'node:crypto'
import { readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { retainAssets } from './retain-assets.mjs'

const [previous, current, previousCommit, commit] = process.argv.slice(2)
const hash = (content) => createHash('sha256').update(content).digest('hex')
if (
  !previous ||
  !current ||
  process.argv.length !== 6 ||
  ![previousCommit, commit].every((id) => /^[a-f0-9]{40}$/.test(id)) ||
  previousCommit === commit
)
  throw new Error('Expected two public dist directories and two distinct full Git commit IDs.')

const index = join(current, 'index.html')
const html = await readFile(index, 'utf8')
if (!html.includes('</head>') || html.includes('name="codex-rc-build"'))
  throw new Error('Expected an unstaged public build.')
const preserved = await retainAssets(previous, current, true, previousCommit)
await writeFile(
  index,
  html.replace('</head>', '<meta name="codex-rc-build" content="' + commit + '">\n</head>'),
)
const report = {
  format: 1,
  commit,
  previousCommit,
  previousIndexSha256: hash(await readFile(join(previous, 'index.html'))),
  currentIndexSha256: hash(await readFile(index)),
  retained: preserved.retained,
  shared: preserved.shared,
}
await writeFile(join(current, 'portable-release.json'), JSON.stringify(report, null, 2) + '\n', {
  flag: 'wx',
})
console.log(JSON.stringify({ commit, previousCommit, retained: report.retained.length }))
