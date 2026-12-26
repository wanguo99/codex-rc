import { createHash } from 'node:crypto'
import { readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { retainAssets } from './retain-assets.mjs'

const [previous, current, previousCommit, commit, ...sources] = process.argv.slice(2)
const hash = (content) => createHash('sha256').update(content).digest('hex')
if (
  !previous ||
  !current ||
  sources.length > 6 ||
  sources.length % 2 !== 0 ||
  ![previousCommit, commit].every((id) => /^[a-f0-9]{40}$/.test(id)) ||
  previousCommit === commit
)
  throw new Error('Expected two public dist directories and two distinct full Git commit IDs.')

const index = join(current, 'index.html')
const html = await readFile(index, 'utf8')
if (!html.includes('</head>') || html.includes('name="codex-rc-build"'))
  throw new Error('Expected an unstaged public build.')
const preserved = await retainAssets(previous, current, true, previousCommit)
let assets = preserved
const assetHistory = [...preserved.assetHistory]
for (let i = 0; i < sources.length; i += 2) {
  const [dir, id] = sources.slice(i, i + 2)
  if (!/^[a-f0-9]{40}$/.test(id)) throw new Error('Invalid recovery commit')
  assets = await retainAssets(dir, current, true, id, true)
  const original = assets.assetHistory[0]
  if (!original) throw new Error('Recovery duplicates the active frontend')
  const index = assetHistory.findIndex((group) => group.every((name) => original.includes(name)))
  if (index >= 0) assetHistory[index] = original
  else if (assetHistory.length < 3) assetHistory.push(original)
  else throw new Error('Recovery does not match a retained frontend')
}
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
  retained: assets.retained,
  assetHistory,
  shared: preserved.shared,
}
await writeFile(join(current, 'portable-release.json'), JSON.stringify(report, null, 2) + '\n', {
  flag: 'wx',
})
console.log(JSON.stringify({ commit, previousCommit, retained: report.retained.length }))
