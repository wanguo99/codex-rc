// node --test scripts/rust_candidate_history_test.mjs in the offline builder.
import assert from 'node:assert/strict'
import { execFileSync, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import {
  copyFileSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from 'node:fs'
import { dirname, join } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { brotliCompressSync, gzipSync } from 'node:zlib'
import { audit, cleanBuild } from './rust_candidate_assets.mjs'

const scripts = dirname(fileURLToPath(import.meta.url))
const stock = join(scripts, '../frontend/scripts')
const manifest = 'portable-release.json'
const index = 'index.html'
const shared = 'common.test-aB_01-99.js'
const restored = 'Returned-12345678.svg'
const bridge = 'Bridge-00000000.webp'
const hash = (body) => createHash('sha256').update(body).digest('hex')
const entry = (label) => 'index-' + label.repeat(8) + '.js'
const css = (label) => 'lazy-' + label.repeat(8) + '.css'
const commit = (step) => (step + 1).toString(16).padStart(40, '0')

// Synthetic entry points exercise the actual clean-build budget script.
const chunks = [
  'theme-bootstrap',
  'startApp',
  'RcApp',
  'SessionWorkspace',
  'sessionPreferences',
  'composerStatus',
  'transcriptStore',
  'terminalControls',
  'mathRenderer',
  'SshTerminal',
  'TaskProgress',
  'SessionMenuEditor',
  'planControls',
  'PlanRelease',
  'DeleteCheck',
  'NotificationPanel',
  'FlowchartPreview',
  'ImageViewer',
  'ReplyNavigation',
  'flowchartWorker',
]

function build(label) {
  const dist = new Map()
  function add(name, source) {
    const body = Buffer.from(source)
    dist.set(name, body)
    if (body.length >= 1024) {
      dist.set(name + '.gz', gzipSync(body))
      dist.set(name + '.br', brotliCompressSync(body))
    }
  }
  add(index, '<head><script src="/assets/' + entry(label) + '"></script></head>')
  add('sw.js', '/* worker ' + label + ' */')
  add('assets/boot.js', '/* boot */')
  add('assets/KaTeX_Main-01234567.woff2', 'f')
  add('assets/' + entry(label), label.repeat(1024))
  add('assets/' + css(label), ('.' + label + '{}').repeat(300))
  add('assets/' + shared, 'x'.repeat(1100))
  if ('ac'.includes(label)) add('assets/' + restored, 'svg')
  if ('bc'.includes(label)) add('assets/' + bridge, 'webp')
  for (const name of chunks) add('assets/' + name + '-12345678.js', 'export {}')
  return dist
}

function readDist(root) {
  const paths = [index, 'sw.js', manifest, ...readdirSync(join(root, 'assets')).map((n) => 'assets/' + n)]
  return new Map(paths.map((name) => [name, readFileSync(join(root, name))]))
}

function chain(t, labels) {
  const base = realpathSync(process.env.TMPDIR)
  assert.doesNotMatch(base, /^\/tmp(?:\/|$)/)
  assert.deepEqual(readdirSync('/sys/class/net'), ['lo'])
  const scratch = mkdtempSync(join(base, 'candidate-history-'))
  t.after(() => rmSync(scratch, { recursive: true, force: true }))
  let previous
  return [...labels].map((label, step) => {
    const root = join(scratch, String(step))
    const dir = join(root, 'dist')
    mkdirSync(join(dir, 'assets'), { recursive: true })
    mkdirSync(join(root, 'scripts'))
    copyFileSync(join(stock, 'check-build-budget.mjs'), join(root, 'scripts/check-build-budget.mjs'))
    const clean = build(label)
    for (const [name, body] of clean) writeFileSync(join(dir, name), body, { flag: 'wx' })
    if (previous) {
      execFileSync(
        process.execPath,
        [join(stock, 'prepare-portable-release.mjs'), previous, dir, commit(step - 1), commit(step)],
        { cwd: scratch, timeout: 15000 },
      )
    }
    previous = dir
    return { root, clean, dist: step ? readDist(dir) : new Map(clean) }
  })
}

function edited(dist, fields) {
  const data = { ...JSON.parse(dist.get(manifest)), ...fields }
  return new Map(dist).set(manifest, Buffer.from(JSON.stringify(data, null, 2) + '\n'))
}

function names(dist) {
  return [...dist.keys()]
    .filter((n) => n.startsWith('assets/') && !/\.(?:br|gz)$/.test(n) && n !== 'assets/boot.js')
    .map((n) => n.slice(7))
    .sort()
}

test('unmarked and stock shared-only releases work without a history grant', (t) => {
  const [raw, stamped] = chain(t, 'aa')
  assert.deepEqual(cleanBuild(raw.dist).clean, raw.clean)
  assert.deepEqual(cleanBuild(stamped.dist).clean, raw.clean)
  assert.deepEqual(JSON.parse(stamped.dist.get(manifest)).assetHistory, [])
  const noManifest = new Map(stamped.dist)
  noManifest.delete(manifest)
  for (const flag of [false, true]) {
    assert.throws(() => cleanBuild(noManifest, flag), /without manifest/)
    assert.throws(() => cleanBuild(edited(stamped.dist, { shared: [] }), flag))
    assert.throws(() => cleanBuild(new Map([[index, raw.dist.get(index)]]), flag), /Missing current/)
    assert.throws(() => cleanBuild(new Map(raw.dist).set('assets/../data', Buffer.from('x')), flag), /path/)
    assert.throws(() => cleanBuild(new Map(raw.dist).set('assets/' + entry('a'), Buffer.alloc(0)), flag))
  }
})

test('real stock history survives backend-only releases, overlaps and eviction', (t) => {
  const releases = chain(t, 'abbcccde')
  const past = ['a', 'a', 'ba', 'ba', 'ba', 'cba', 'dcb']
  for (const [i, { dist, clean }] of releases.slice(1).entries()) {
    const report = JSON.parse(dist.get(manifest))
    const expected = [...past[i]].map((label) => names(build(label)))
    assert.deepEqual(report.assetHistory, expected)
    const checked = cleanBuild(dist, true)
    assert.deepEqual(checked.clean, clean)
    assert.equal(checked.encoded, [...dist.keys()].filter((p) => /\.(br|gz)$/.test(p)).length)
    assert.deepEqual(checked.retained, new Set(report.retained.map(({ name }) => 'assets/' + name)))
    if (i === 0) assert.deepEqual(cleanBuild(dist), checked)
    else assert.throws(() => cleanBuild(dist), /Unknown retained history/)
  }
  const firstC = JSON.parse(releases[3].dist.get(manifest))
  assert.ok(!firstC.shared.some((item) => item.name === restored))
  assert.ok(firstC.shared.some((item) => item.name === bridge))
  assert.ok(!releases.at(-1).dist.has('assets/' + entry('a')))
})

test('history has at most three distinct non-current sets and exact coverage', (t) => {
  const { dist, clean } = chain(t, 'abc').at(-1)
  const {
    assetHistory: [b, a],
    shared: rows,
  } = JSON.parse(dist.get(manifest))
  const active = names(clean)
  cleanBuild(dist, true)
  for (const assetHistory of [
    null,
    {},
    [],
    [b],
    [a, b],
    [b, a, a],
    [b, a, active],
    [b, a, []],
    [b, a, null],
    [b, a, [shared], [bridge]],
    [b, a, ['missing-99999999.js']],
    [b, a, [123]],
    [[...b].reverse(), a],
    [[...b, b[0]].sort(), a],
  ]) {
    assert.throws(() => cleanBuild(edited(dist, { assetHistory }), true))
  }
  assert.throws(() => cleanBuild(edited(dist, { shared: rows.filter((r) => r.name !== bridge) }), true))
  for (const option of [1, 'true', {}, null]) assert.throws(() => cleanBuild(dist, option))
})

test('manifest schema, identity and unique marker are mandatory, even with authorization', (t) => {
  const { dist, clean } = chain(t, 'ab').at(-1)
  const raw = dist.get(manifest).toString()
  const data = JSON.parse(raw)
  const html = dist.get(index).toString()
  for (const flag of [false, true]) {
    for (const fields of [
      { format: true },
      { extra: 1 },
      { previousCommit: data.commit },
      { commit: 'b'.repeat(40) },
      { previousCommit: 'A'.repeat(40) },
      { previousIndexSha256: 'g'.repeat(64) },
      { currentIndexSha256: '0'.repeat(64) },
      { shared: {} },
      { retained: null },
      ...Object.keys(data).map((field) => ({ [field]: undefined })),
    ])
      assert.throws(() => cleanBuild(edited(dist, fields), flag))
    for (const invalid of [
      raw.replace('"format":', '"format": 1, "format":'),
      raw.replace('"name":', '"name": "dropped", "name":'),
      raw.replace('"format": 1', '"format": 1.0'),
      raw.replace(/"bytes": (\d+)/, '"bytes": $1.0'),
    ])
      assert.throws(() => cleanBuild(new Map(dist).set(manifest, Buffer.from(invalid)), flag), /Ambiguous/)
    for (const body of [
      clean.get(index),
      Buffer.from(html.replace(data.commit, data.previousCommit)),
      Buffer.from(html.replace('</head>', ' </head>')),
      Buffer.from(html + '<!-- CODEX-RC-BUILD -->'),
      Buffer.from(html + '</head>'),
      Buffer.concat([dist.get(index), Buffer.from([255])]),
    ]) {
      const forged = edited(dist, { currentIndexSha256: hash(body) }).set(index, body)
      assert.throws(() => cleanBuild(forged, flag))
    }
  }
})

test('retained and shared records bind sorted, distinct, named bytes', (t) => {
  const { dist } = chain(t, 'abc').at(-1)
  const data = JSON.parse(dist.get(manifest))
  for (const key of ['retained', 'shared']) {
    const [row, ...rest] = data[key]
    const path = 'assets/' + row.name
    const missing = new Map(dist)
    missing.delete(path)
    assert.throws(() => cleanBuild(missing, true), /Bad retention/)
    assert.throws(() => cleanBuild(new Map(dist).set(path, Buffer.alloc(row.bytes)), true), /Bad retention/)
    for (const fields of [
      { name: '../' + row.name },
      { name: 'boot.js' },
      { extra: 'x' },
      { bytes: row.bytes + 1 },
      { bytes: String(row.bytes) },
      { bytes: true },
      { sha256: '0'.repeat(64) },
      { sha256: undefined },
    ]) {
      assert.throws(() => cleanBuild(edited(dist, { [key]: [{ ...row, ...fields }, ...rest] }), true))
    }
    for (const rows of [[row, row, ...rest], [...data[key]].reverse(), [null]]) {
      assert.throws(() => cleanBuild(edited(dist, { [key]: rows }), true))
    }
  }
  assert.throws(() => cleanBuild(edited(dist, { retained: data.shared }), true), /Duplicate prior asset/)
})

test('only retained encodings may be missing, supplied streams must match and be fully consumed', (t) => {
  const { dist, clean } = chain(t, 'abc').at(-1)
  const omitted = new Map(dist)
  for (const name of [entry('a'), css('b')]) {
    const path = 'assets/' + name
    for (const suffix of ['.gz', '.br']) {
      assert.ok(omitted.delete(path + suffix))
      const wrong = Buffer.alloc(dist.get(path).length, 0)
      const encoded = suffix === '.gz' ? gzipSync(wrong) : brotliCompressSync(wrong)
      assert.throws(() => cleanBuild(new Map(dist).set(path + suffix, encoded), true), /Invalid encoding/)
    }
    const trailing = Buffer.concat([dist.get(path + '.br'), Buffer.from('trailing')])
    assert.throws(() => cleanBuild(new Map(dist).set(path + '.br', trailing), true), /Invalid encoding/)
  }
  const checked = cleanBuild(omitted, true)
  assert.deepEqual(checked.clean, clean)
  assert.equal(checked.encoded, cleanBuild(dist, true).encoded - 4)
  for (const name of [entry('c'), shared]) {
    for (const suffix of ['.gz', '.br']) {
      const missing = new Map(dist)
      assert.ok(missing.delete('assets/' + name + suffix))
      assert.throws(() => cleanBuild(missing, true), /Missing precompressed file/)
    }
  }
  for (const name of [
    'unknown-12345678.js.gz',
    'boot.js.br',
    restored + '.br',
    'PlanRelease-12345678.js.gz',
  ]) {
    const orphan = new Map(dist).set('assets/' + name, Buffer.from('invalid'))
    assert.throws(() => cleanBuild(orphan, true), /Unexpected encoded file/)
  }
})

test('only an explicit CLI grant admits multi-generation budgets and preserves the full inventory', async (t) => {
  const [raw] = chain(t, 'c')
  const [, single] = chain(t, 'ac')
  const last = chain(t, 'abc').at(-1)
  const cli = (...flags) =>
    spawnSync(process.execPath, [join(scripts, 'rust_candidate_assets.mjs'), last.root, ...flags], {
      encoding: 'utf8',
      timeout: 20000,
      env: { ...process.env, VERIFIED_HISTORY: '1' },
    })
  for (const args of [[], ['--modules'], ['--verified-history', '--verified-history'], ['--history']]) {
    const result = cli(...args)
    assert.ifError(result.error)
    assert.equal(result.status, 1)
    assert.equal(result.stdout, '')
    assert.match(
      result.stderr,
      args[0] && args[0] !== '--modules' ? /Expected FRONTEND/ : /Unknown retained history/,
    )
  }
  const result = cli('--verified-history')
  assert.equal(result.status, 0, result.stderr)
  const receipt = JSON.parse(result.stdout)
  assert.equal(receipt.budget.sessionPreferencesRaw.max, 5000)
  assert.equal(receipt.budget.sessionPreferences.max, 2300)
  assert.deepEqual(receipt, await audit(last.root, false, true))
  await assert.rejects(audit(last.root), /Unknown retained history/)
  assert.deepEqual(receipt.budget, (await audit(raw.root)).budget)
  assert.deepEqual(receipt.budget, (await audit(single.root)).budget)
  assert.deepEqual(
    receipt.files,
    Object.fromEntries([...last.dist].map(([name, body]) => [name, hash(body)])),
  )
  assert.deepEqual(readDist(join(last.root, 'dist')), last.dist)
})
