// F24-098. Read-only check of a stock or staged workbench in the offline builder.
// node scripts/build/rust_candidate_assets.mjs frontend [--modules]
import assert from 'node:assert/strict'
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

export function checkCompression(dist, retained = new Set(), adaptive = false) {
  const expected = new Set()
  for (const [name, body] of dist) {
    if (!code.test(name) || (!adaptive && !retained.has(name) && body.length < 1024)) continue
    for (const [suffix, decode] of [
      ['.gz', gunzipSync],
      ['.br', brotliDecompressSync],
    ]) {
      const path = name + suffix
      // retain-assets.mjs can omit an unavailable or corrupt old representation.
      if ((retained.has(name) || adaptive) && !dist.has(path)) continue
      const encoded = dist.get(path)
      assert.ok(encoded, 'Missing precompressed file ' + path)
      const { buffer, engine } = decode(encoded, { info: true, maxOutputLength: body.length })
      assert.ok(buffer.equals(body) && engine.bytesWritten === encoded.length, 'Invalid encoding ' + path)
      if (adaptive && !retained.has(name)) {
        assert.ok(body.length - encoded.length >= 96 && dist.has(name + '.gz'), 'Invalid compression selection ' + path)
      }
      expected.add(path)
    }
  }
  for (const name of dist.keys()) {
    if (/\.(?:gz|br)$/i.test(name)) assert.ok(expected.has(name), 'Unexpected encoded file ' + name)
  }
  return expected.size
}

function cleanBuild(dist) {
  const clean = new Map(dist)
  const retained = new Set()
  if (dist.has('portable-release.json')) {
    const manifest = JSON.parse(dist.get('portable-release.json'))
    assert.equal(manifest.format, 1)
    assert.match(manifest.commit, /^[0-9a-f]{40}$/)
    assert.match(manifest.previousCommit, /^[0-9a-f]{40}$/)
    assert.notEqual(manifest.commit, manifest.previousCommit)
    const index = dist.get('index.html')
    assert.equal(hash(index), manifest.currentIndexSha256)
    const marker = '<meta name="codex-rc-build" content="' + manifest.commit + '">\n</head>'
    assert.equal(index.toString().split(marker).length, 2, 'Invalid staged build marker')
    clean.set('index.html', Buffer.from(index.toString().replace(marker, '</head>')))
    clean.delete('portable-release.json')
    const prior = new Set()
    for (const item of [...manifest.shared, ...manifest.retained]) {
      assert.match(item.name, immutable)
      assert.ok(!prior.has(item.name), 'Duplicate prior asset ' + item.name)
      prior.add(item.name)
      const name = 'assets/' + item.name
      const body = clean.get(name)
      assert.ok(body && item.bytes === body.length && item.sha256 === hash(body), 'Bad retention ' + name)
    }
    for (const item of manifest.retained) {
      const name = 'assets/' + item.name
      retained.add(name)
      for (const suffix of ['', '.gz', '.br']) clean.delete(name + suffix)
    }
    // Only a clean previous workbench is accounted for by this two-source audit.
    const current = [...clean.keys()].filter(
      (name) => name.startsWith('assets/') && immutable.test(name.slice(7)),
    )
    const same = current.length === prior.size && current.every((name) => prior.has(name.slice(7)))
    assert.deepEqual(manifest.assetHistory, same ? [] : [[...prior].sort()], 'Unknown retained history')
  }
  return { clean, retained }
}

function budgets(frontend, clean, staged, adaptive) {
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
      if (adaptive) {
        copyFileSync(join(frontend, 'scripts/build-dependencies.mjs'), join(scratch, 'scripts/build-dependencies.mjs'))
        mkdirSync(join(scratch, '.vite'))
        copyFileSync(join(frontend, '.vite/budget-graph.json'), join(scratch, '.vite/budget-graph.json'))
      }
      for (const [name, bytes] of clean) {
        const path = join(scratch, 'dist', name)
        mkdirSync(dirname(path), { recursive: true })
        writeFileSync(path, bytes, { flag: 'wx' })
      }
    }
    const { stdout: report, stderr, status } = spawnSync(process.execPath, [entry], { encoding: 'utf8' })
    assert.equal(status, 0, stderr || 'Budget script failed')
    const success = adaptive ? '\nPASS all clean-build size budgets' : '\nPASS local clean-build size budgets'
    assert.ok(report.trimEnd().endsWith(success), 'Incomplete budget check')
    const checks = JSON.parse(report.slice(0, report.lastIndexOf(success)))
    if (adaptive) {
      assert.ok(Array.isArray(checks.indirect))
      assert.deepEqual(Object.keys(checks.full).sort(), ['workspace', 'workspaceWithControllers'])
      for (const [name, size] of Object.entries(checks.full)) {
        assert.ok(Number.isSafeInteger(size) && size >= 0 && size <= checks[name].max, 'Invalid full budget ' + name)
      }
    }
    for (const [name, { actual, max }] of Object.entries(checks)) {
      if (adaptive && ['full', 'indirect'].includes(name)) continue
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

export async function audit(frontend, modules = false) {
  const root = resolve(frontend)
  const dist = files(join(root, 'dist'))
  const { clean, retained } = cleanBuild(dist)
  const adaptive = files(join(root, 'scripts')).has('build-dependencies.mjs')
  const encoded = checkCompression(dist, retained, adaptive)
  const budget = budgets(root, clean, dist.has('portable-release.json'), adaptive)
  return {
    files: Object.fromEntries([...dist].map(([name, body]) => [name, hash(body)])),
    encoded,
    budget,
    ...(modules ? { modules: await renderedModules(root, clean) } : {}),
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [root, option, ...extra] = process.argv.slice(2)
  assert.ok(root && (!option || option === '--modules') && !extra.length, 'Expected FRONTEND [--modules]')
  console.log(JSON.stringify(await audit(root, Boolean(option))))
}
