// F24-098. Read-only check of a stock or staged workbench in the offline builder.
// node scripts/rust_candidate_assets.mjs frontend [--modules] [--verified-history]
// Only pass --verified-history after the caller has authenticated the source chain.
import assert from 'node:assert/strict'
import { isUtf8 } from 'node:buffer'
import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import {
  copyFileSync,
  lstatSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { brotliDecompressSync, gunzipSync } from 'node:zlib'

const code = /^assets\/[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*-[A-Za-z0-9_-]{8,}\.(?:js|css)$/
const immutable = /^[\w-]+(?:\.[\w-]+)*-[\w-]{8,}\.(?:js|css|ttf|woff2?|png|svg|webp|ico)$/
const hash = (data) => createHash('sha256').update(data).digest('hex')

function files(root, subdir = '', result = new Map()) {
  const dir = join(root, subdir)
  assert.equal(realpathSync(dir), dir, 'Unexpected symlink in workbench')
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const name = join(subdir, entry.name)
    if (entry.isDirectory()) files(root, name, result)
    else {
      assert.ok(entry.isFile(), 'Unexpected workbench entry ' + name)
      result.set(name, readFileSync(join(root, name)))
    }
  }
  return result
}

export function checkCompression(dist, retained = new Set()) {
  const expected = new Set()
  for (const [name, body] of dist) {
    if (!code.test(name) || body.length < 1024) continue
    for (const [suffix, decode] of [
      ['.gz', gunzipSync],
      ['.br', brotliDecompressSync],
    ]) {
      const path = name + suffix
      // retain-assets.mjs can omit an unavailable or corrupt old representation.
      if (retained.has(name) && !dist.has(path)) continue
      const encoded = dist.get(path)
      assert.ok(encoded, 'Missing precompressed file ' + path)
      const { buffer, engine } = decode(encoded, { info: true, maxOutputLength: body.length })
      assert.ok(buffer.equals(body) && engine.bytesWritten === encoded.length, 'Invalid encoding ' + path)
      expected.add(path)
    }
  }
  for (const name of dist.keys()) {
    if (/\.(?:gz|br)$/i.test(name)) assert.ok(expected.has(name), 'Unexpected encoded file ' + name)
  }
  return expected.size
}

function readManifest(raw) {
  assert.ok(isUtf8(raw), 'Invalid manifest encoding')
  const text = raw.toString()
  const manifest = JSON.parse(text)
  assert.ok(manifest && typeof manifest === 'object' && !Array.isArray(manifest), 'Invalid manifest object')
  assert.deepEqual(Object.keys(manifest).sort(), [
    'assetHistory',
    'commit',
    'currentIndexSha256',
    'format',
    'previousCommit',
    'previousIndexSha256',
    'retained',
    'shared',
  ])
  // No string in this ASCII schema contains whitespace or needs escaping.
  // Round-trip tokens to reject duplicate keys and non-integer numeric spellings.
  assert.ok(text.replace(/[ \t\r\n]/g, '') === JSON.stringify(manifest), 'Ambiguous retention manifest')
  assert.equal(manifest.format, 1)
  assert.match(manifest.commit, /^[0-9a-f]{40}$/)
  assert.match(manifest.previousCommit, /^[0-9a-f]{40}$/)
  assert.notEqual(manifest.commit, manifest.previousCommit)
  assert.match(manifest.previousIndexSha256, /^[0-9a-f]{64}$/)
  return manifest
}

function assetGroup(dist, records, prior) {
  assert.ok(Array.isArray(records), 'Invalid retention group')
  const names = new Set()
  let previous
  for (const item of records) {
    assert.ok(item && typeof item === 'object' && !Array.isArray(item), 'Invalid retention record')
    assert.deepEqual(Object.keys(item).sort(), ['bytes', 'name', 'sha256'])
    assert.match(item.name, immutable)
    assert.ok(!prior.has(item.name), 'Duplicate prior asset ' + item.name)
    assert.ok(!previous || previous.localeCompare(item.name, 'en') < 0, 'Unsorted retention records')
    const name = 'assets/' + item.name
    const body = dist.get(name)
    assert.ok(
      body &&
        Number.isSafeInteger(item.bytes) &&
        item.bytes > 0 &&
        item.bytes === body.length &&
        item.sha256 === hash(body),
      'Bad retention ' + name,
    )
    prior.add(item.name)
    names.add(item.name)
    previous = item.name
  }
  return names
}

function checkHistory(history, current, shared, retained, prior, verifiedHistory) {
  assert.ok(Array.isArray(history) && history.length <= 3, 'Invalid history length')
  const generations = new Set([JSON.stringify([...current].sort())])
  const inherited = new Set()
  for (const group of history) {
    assert.ok(Array.isArray(group) && group.length > 0, 'Invalid history generation')
    for (const name of group) {
      assert.ok(current.has(name) || retained.has(name), 'Unknown history asset')
      if (!current.has(name)) inherited.add(name)
    }
    // Generation members use JS default sorting, unlike the two record lists.
    assert.deepEqual(group, [...new Set(group)].sort(), 'Unsorted or duplicate history asset')
    const key = JSON.stringify(group)
    assert.ok(!generations.has(key), 'Repeated or current history generation')
    generations.add(key)
  }
  assert.deepEqual(inherited, retained, 'Retained assets outside history')
  // A backend-only predecessor shares every current file and is omitted from
  // history. Otherwise only the newest generation determines the shared set.
  if (shared.size !== current.size) {
    assert.ok(history.length, 'Missing previous generation')
    assert.deepEqual(shared, new Set(history[0].filter((name) => current.has(name))), 'Wrong shared assets')
  }
  if (!verifiedHistory) {
    // Preserve the two-source assertion, even for a single surviving group.
    const same = current.size === prior.size && [...current].every((name) => prior.has(name))
    assert.deepEqual(history, same ? [] : [[...prior].sort()], 'Unknown retained history')
  }
}

export function cleanBuild(dist, verifiedHistory = false) {
  assert.equal(typeof verifiedHistory, 'boolean', 'Expected explicit history authorization')
  const clean = new Map(dist)
  const retained = new Set()
  const current = new Set()
  for (const [name, body] of dist) {
    assert.match(name, /^(?:[\w-]+\/)*[\w-]+(?:\.[\w-]+)*$/, 'Invalid workbench path')
    assert.ok(Buffer.isBuffer(body) && body.length > 0, 'Invalid workbench bytes')
    if (name.startsWith('assets/') && immutable.test(name.slice(7))) current.add(name.slice(7))
  }
  const index = dist.get('index.html')
  assert.ok(index?.length && isUtf8(index), 'Invalid workbench index')
  const html = index.toString()
  if (dist.has('portable-release.json')) {
    const manifest = readManifest(dist.get('portable-release.json'))
    assert.equal(hash(index), manifest.currentIndexSha256)
    const marker = '<meta name="codex-rc-build" content="' + manifest.commit + '">\n</head>'
    assert.equal(html.split(marker).length, 2, 'Invalid staged build marker')
    assert.equal(html.toLowerCase().split('codex-rc-build').length, 2, 'Duplicate build marker')
    assert.equal(html.split('</head>').length, 2, 'Ambiguous index head')
    clean.set('index.html', Buffer.from(html.replace(marker, '</head>')))
    clean.delete('portable-release.json')
    const prior = new Set()
    const shared = assetGroup(dist, manifest.shared, prior)
    const inherited = assetGroup(dist, manifest.retained, prior)
    for (const asset of inherited) {
      const name = 'assets/' + asset
      current.delete(asset)
      retained.add(name)
      for (const suffix of ['', '.gz', '.br']) clean.delete(name + suffix)
    }
    checkHistory(manifest.assetHistory, current, shared, inherited, prior, verifiedHistory)
  } else {
    assert.ok(!/codex-rc-build/i.test(html), 'Build marker without manifest')
  }
  assert.ok(current.size > 0, 'Missing current immutable assets')
  return { clean, retained, encoded: checkCompression(dist, retained) }
}

function budgets(frontend, clean, staged) {
  const script = join(frontend, 'scripts/check-build-budget.mjs')
  assert.ok(lstatSync(script).isFile())
  let scratch
  try {
    let entry = script
    if (staged) {
      // The stock script resolves ../dist relative to its own module. Give it
      // only this revision's bytes, without altering either input directory.
      const dir = realpathSync(process.env.TMPDIR)
      assert.ok(!/^\/tmp(?:\/|$)/.test(dir))
      scratch = mkdtempSync(join(dir, 'budget-'))
      mkdirSync(join(scratch, 'scripts'))
      entry = join(scratch, 'scripts/check-build-budget.mjs')
      copyFileSync(script, entry)
      for (const [name, bytes] of clean) {
        const path = join(scratch, 'dist', name)
        mkdirSync(dirname(path), { recursive: true })
        writeFileSync(path, bytes, { flag: 'wx' })
      }
    }
    const { stdout: report, stderr, status } = spawnSync(process.execPath, [entry], { encoding: 'utf8' })
    assert.equal(status, 0, stderr || 'Budget script failed')
    const success = '\nPASS local clean-build size budgets'
    assert.ok(report.trimEnd().endsWith(success), 'Incomplete budget check')
    const checks = JSON.parse(report.slice(0, report.lastIndexOf(success)))
    for (const [name, { actual, max }] of Object.entries(checks)) {
      assert.ok(Number.isSafeInteger(actual) && actual <= max, 'Invalid budget ' + name)
    }
    assert.equal(
      checks.cleanDist.actual,
      [...clean.values()].reduce((sum, data) => sum + data.length, 0),
    )
    return checks
  } finally {
    if (scratch) rmSync(scratch, { recursive: true })
  }
}

async function renderedModules(root, clean) {
  // Recover Rollup's module ownership without adding source maps or changing
  // the frontend config. Check the actual minified output, including workers.
  const { build } = await import(pathToFileURL(join(root, 'node_modules/vite/dist/node/index.js')))
  const workers = []
  const result = await build({
    root,
    configLoader: 'native',
    logLevel: 'warn',
    build: { write: false },
    worker: {
      plugins: () => [
        {
          name: 'codex-rc-audit-worker',
          generateBundle(_options, bundle) {
            workers.push(...Object.values(bundle))
          },
        },
      ],
    },
  })
  const expected = files(join(root, 'public'))
  const modules = {}
  for (const output of [...result.output, ...workers]) {
    const name = output.fileName
    const bytes = Buffer.from(output.code ?? output.source)
    if (expected.has(name)) assert.ok(bytes.equals(expected.get(name)), 'Conflicting output ' + name)
    expected.set(name, bytes)
    if (output.type !== 'chunk') continue
    modules[name] = []
    for (const [id, info] of Object.entries(output.modules)) {
      if (!id.includes('/node_modules/')) continue
      const path = relative(root, id.replace(/^\0/, '').split('?')[0])
      assert.ok(path.startsWith('node_modules/'), 'Unexpected rendered package ' + name)
      if (path.endsWith('.css')) {
        for (const stylesheet of output.viteMetadata.importedCss) {
          modules[stylesheet] ??= []
          modules[stylesheet].push(path)
        }
      } else if (info.renderedLength) modules[name].push(path)
    }
    modules[name].sort()
  }
  for (const [name, body] of expected) {
    assert.ok(clean.get(name)?.equals(body), 'Rebuilt workbench differs at ' + name)
  }
  for (const name of clean.keys()) {
    assert.ok(expected.has(name) || /\.(br|gz)$/.test(name), 'Undeclared workbench file ' + name)
  }
  return modules
}

export async function audit(frontend, modules = false, verifiedHistory = false) {
  const root = resolve(frontend)
  const dist = files(join(root, 'dist'))
  const { clean, encoded } = cleanBuild(dist, verifiedHistory)
  const budget = budgets(root, clean, dist.has('portable-release.json'))
  return {
    files: Object.fromEntries([...dist].map(([name, body]) => [name, hash(body)])),
    encoded,
    budget,
    ...(modules ? { modules: await renderedModules(root, clean) } : {}),
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [root, ...options] = process.argv.slice(2)
  assert.ok(
    root &&
      !root.startsWith('--') &&
      new Set(options).size === options.length &&
      options.every((option) => option === '--modules' || option === '--verified-history'),
    'Expected FRONTEND [--modules] [--verified-history]',
  )
  console.log(
    JSON.stringify(await audit(root, options.includes('--modules'), options.includes('--verified-history'))),
  )
}
