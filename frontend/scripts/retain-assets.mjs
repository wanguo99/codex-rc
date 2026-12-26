// Only the public, fingerprinted Vite assets are eligible. No old HTML,
// boot script, service worker, API content, configuration or private state.
import { createHash } from 'node:crypto'
import { constants as C } from 'node:fs'
import { lstat, open, readdir, realpath, writeFile, rename, mkdtemp, rm } from 'node:fs/promises'
import { dirname, join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { brotliDecompressSync, gunzipSync } from 'node:zlib'

const fingerprint =
  /^[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*-[A-Za-z0-9_-]{8,}\.(?:js|css|ttf|woff2?|png|svg|webp|ico)$/
const executable = /\.(?:js|css)$/
const manifestName = '.static-asset-retention.json'
const hash = (bytes) => createHash('sha256').update(bytes).digest('hex')

async function publicDirectory(dist) {
  const root = resolve(dist)
  if ((await realpath(root)) !== root || !(await lstat(root)).isDirectory())
    throw new Error('Expected a real dist directory')
  const assets = join(root, 'assets')
  if (!(await lstat(assets)).isDirectory() || (await realpath(assets)) !== assets)
    throw new Error('Expected a real public assets directory')
  await readRegular(join(root, 'index.html'))
  return assets
}

async function readRegular(path) {
  // O_NOFOLLOW also refuses a file switched to a symlink after directory inspection.
  const file = await open(path, C.O_RDONLY | C.O_NOFOLLOW | C.O_NONBLOCK)
  try {
    if (!(await file.stat()).isFile()) throw new Error('Expected a regular asset file')
    return await file.readFile()
  } finally {
    await file.close()
  }
}

async function readOptional(path) {
  try {
    return await readRegular(path)
  } catch (error) {
    if (error.code === 'ENOENT') return null
    throw error
  }
}

async function inventory(directory) {
  const entries = new Map()
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    if (!fingerprint.test(entry.name)) continue
    if (!entry.isFile()) throw new Error('Non-regular fingerprinted asset: ' + entry.name)
    const bytes = await readRegular(join(directory, entry.name))
    entries.set(entry.name, { name: entry.name, bytes: bytes.length, sha256: hash(bytes) })
  }
  return entries
}

function matches(record, bytes) {
  return record.bytes === bytes.length && record.sha256 === hash(bytes)
}

function validatedManifest(data, current) {
  if (data.version !== 1 || !Array.isArray(data.build) || !Array.isArray(data.retained))
    throw new Error('Invalid static asset retention manifest')
  const all = [...data.build, ...data.retained]
  const names = new Set()
  for (const item of all) {
    const present = current.get(item?.name)
    if (!present || names.has(item.name) || present.bytes !== item.bytes || present.sha256 !== item.sha256)
      throw new Error('Manifest no longer matches the staged assets')
    names.add(item.name)
  }
  if (names.size !== current.size) throw new Error('Unexpected assets outside the manifest')
  return data
}

function sorted(items) {
  return [...items].sort((a, b) => a.name.localeCompare(b.name, 'en'))
}

// Validate every collision before copying anything; repeat runs preserve provenance.
export async function retainAssets(
  previousDist,
  candidateDist,
  apply = false,
  previousCommit,
  originalOnly = false,
) {
  const previous = await publicDirectory(previousDist)
  const candidate = await publicDirectory(candidateDist)
  if (previous === candidate) throw new Error('Previous and candidate assets must differ')
  const old = await inventory(previous)
  const inherited = new Map()
  let history = []
  // Track distinct public asset sets. A backend-only deployment must not
  // evict the lazy imports of tabs still using the preceding frontend.
  if (previousCommit) {
    const previousRoot = dirname(previous)
    const raw = await readOptional(join(previousRoot, 'portable-release.json'))
    if (raw) {
      const prior = JSON.parse(raw.toString('utf8'))
      if (
        prior.format !== 1 ||
        prior.commit !== previousCommit ||
        prior.currentIndexSha256 !== hash(await readRegular(join(previousRoot, 'index.html'))) ||
        !Array.isArray(prior.retained)
      )
        throw new Error('Previous release identity mismatch')
      for (const entry of prior.retained) {
        const actual = old.get(entry.name)
        if (!actual || actual.bytes !== entry.bytes || actual.sha256 !== entry.sha256)
          throw new Error('Previous retained asset mismatch')
        inherited.set(entry.name, actual)
        old.delete(entry.name)
      }
      history =
        prior.assetHistory ??
        (prior.shared && prior.retained.length
          ? [[...prior.shared, ...prior.retained].map((entry) => entry.name)]
          : [])
      if (
        !Array.isArray(history) ||
        history.length > 3 ||
        history.some(
          (group) => !Array.isArray(group) || group.some((name) => !old.has(name) && !inherited.has(name)),
        )
      )
        throw new Error('Invalid previous asset history')
    }
  }
  const current = await inventory(candidate)
  const manifest = join(dirname(resolve(candidateDist)), manifestName)
  const existing = await readOptional(manifest)
  const provenance = existing
    ? validatedManifest(JSON.parse(existing.toString('utf8')), current)
    : { version: 1, build: sorted(current.values()), retained: [] }
  const names = (items) => items.map((item) => item.name).sort()
  const active = JSON.stringify(names(provenance.build))
  const generations = new Map()
  for (const group of [[...old.keys()], ...(originalOnly ? [] : history)]) {
    const sortedGroup = [...new Set(group)].sort()
    const key = JSON.stringify(sortedGroup)
    if (key !== active) generations.set(key, sortedGroup)
  }
  const assetHistory = [...generations.values()].slice(0, 3)
  const shared = sorted([...old.values()].filter((item) => current.has(item.name)))
  for (const name of assetHistory.flat()) {
    if (inherited.has(name)) old.set(name, inherited.get(name))
  }
  const additions = []
  for (const [name, record] of old) {
    const present = current.get(name)
    if (present && present.sha256 !== record.sha256)
      throw new Error('Immutable asset content differs: ' + name)
    if (!present) {
      // An orphan encoded variant would shadow the verified identity file after
      // copying. Never publish it or overwrite an unexpected candidate file.
      for (const suffix of ['.gz', '.br']) {
        try {
          await lstat(join(candidate, name + suffix))
          throw new Error('Unexpected encoded candidate asset: ' + name)
        } catch (error) {
          if (error.code !== 'ENOENT') throw error
        }
      }
      additions.push(record)
    }
  }

  const retained = sorted([...provenance.retained, ...additions])
  const result = {
    readOnly: !apply,
    version: 1,
    build: provenance.build,
    retained,
    additions: sorted(additions),
    shared,
    assetHistory,
    candidateBytes: retained.reduce((total, item) => total + item.bytes, 0),
  }
  if (!apply) return result

  // The candidate is private and not serving requests yet; on an ordinary
  // staging error remove only the files created by this invocation. Neither
  // the previous build nor existing candidate assets are ever overwritten.
  const created = []
  let published = false
  const create = async (path, bytes) => {
    const file = await open(path, 'wx', 0o600)
    created.push(path)
    try {
      await file.writeFile(bytes)
    } finally {
      await file.close()
    }
  }
  const temp = await mkdtemp(join(dirname(manifest), '.retention-'))
  try {
    // Invalid/missing older encoded representations are omitted; verified
    // identity files remain available.
    for (const record of additions) {
      const source = join(previous, record.name)
      const destination = join(candidate, record.name)
      const bytes = await readRegular(source)
      if (!matches(record, bytes)) throw new Error('Source asset changed during staging')
      await create(destination, bytes)
      if (!executable.test(record.name)) continue
      for (const [suffix, decode] of [
        ['.gz', gunzipSync],
        ['.br', brotliDecompressSync],
      ]) {
        const encoded = await readOptional(source + suffix)
        if (!encoded) continue
        let valid = false
        try {
          valid = decode(encoded, { maxOutputLength: Math.max(1, bytes.length) }).equals(bytes)
        } catch {
          // Invalid encodings must not be carried into a new release.
        }
        if (valid) await create(destination + suffix, encoded)
      }
    }
    // The manifest lives outside public dist; atomically publish only after
    // all additions are staged.
    const file = join(temp, 'manifest')
    await writeFile(file, JSON.stringify({ version: 1, build: result.build, retained }, null, 2) + '\n', {
      flag: 'wx',
      mode: 0o600,
    })
    await rename(file, manifest)
    published = true
  } finally {
    if (!published) for (const path of created.reverse()) await rm(path, { force: true })
    await rm(temp, { recursive: true, force: true })
  }
  return result
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [previous, candidate, ...flags] = process.argv.slice(2)
  if (!previous || !candidate || flags.some((flag) => flag !== '--apply') || flags.length > 1) {
    console.error('Usage: node scripts/retain-assets.mjs PREVIOUS_DIST CANDIDATE_DIST [--apply]')
    process.exitCode = 2
  } else {
    try {
      const result = await retainAssets(previous, candidate, flags.includes('--apply'))
      console.log(
        JSON.stringify({
          readOnly: result.readOnly,
          buildAssets: result.build.length,
          retainedAssets: result.retained.length,
          newAssets: result.additions.length,
          retainedBytes: result.candidateBytes,
        }),
      )
    } catch (error) {
      console.error('Static retention failed:', error.message)
      process.exitCode = 1
    }
  }
}
