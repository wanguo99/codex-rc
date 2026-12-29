// Each phase pays for its complete synchronous import tree (including CSS)
// once. Use the initial render only; genuinely lazy imports start a new phase.
import assert from 'node:assert/strict'

export function loadGroups(chunks, sizes) {
  const byFile = new Map(chunks.map((c) => [c.file, c]))
  assert.equal(byFile.size, chunks.length, 'Duplicate chunk in the build graph')
  const byGroup = new Map()
  const group = (name) => {
    if (!byGroup.has(name)) byGroup.set(name, new Set())
    return byGroup.get(name)
  }
  for (const { name, file, css } of chunks) {
    for (const resource of [file, ...css]) {
      assert.ok(sizes.has(resource), 'Missing built resource ' + resource)
      group(name).add(resource)
    }
  }
  // The theme bootstrap, classic boot script and worker are standalone assets.
  // They are emitted outside the page's Rollup module graph.
  for (const path of sizes.keys()) {
    if (path === 'assets/boot.js') group('boot').add(path)
    const special = /^assets\/(theme-bootstrap|flowchartWorker)-[^/]+\.js$/.exec(path)
    if (special) group(special[1]).add(path)
  }
  const mapped = new Set([...byGroup.values()].flatMap((paths) => [...paths]))
  for (const file of sizes.keys()) assert.ok(mapped.has(file), 'Unmapped resource ' + file)
  function collect(keys, transitive = false) {
    const result = new Set()
    function visit(file) {
      if (result.has(file)) return
      assert.ok(sizes.has(file), 'Unknown import ' + file)
      result.add(file)
      if (!transitive) return
      const chunk = byFile.get(file)
      if (chunk) for (const child of [...chunk.imports, ...chunk.css]) visit(child)
    }
    for (const key of keys) {
      assert.ok(byGroup.get(key)?.size, 'Missing logical group ' + key)
      for (const file of group(key)) visit(file)
    }
    return result
  }
  function measure(files, field = 'wire') {
    let size = 0
    for (const file of files) size += sizes.get(file)[field]
    return size
  }
  const startup = collect(['boot', 'index', 'theme-bootstrap'], true)
  const login = collect(['startApp', 'RcApp'], true).union(startup)
  const workspace = collect(['SessionWorkspace'], true)
  assert.ok(
    chunks.some((c) => c.entry && c.name === 'index'),
    'Expected HTML entry',
  )
  assert.ok(
    chunks.some((c) => c.dynamic && c.name === 'SessionWorkspace'),
    'Expected lazy workspace',
  )
  const controllers = collect(['transcriptStore', 'terminalControls'])
  const protectedFiles = controllers.union(collect(['SessionWorkspace', 'composerStatus']))
  if (byGroup.has('sessionPreferences'))
    for (const file of group('sessionPreferences')) protectedFiles.add(file)
  for (const path of protectedFiles) {
    assert.ok(workspace.has(path), 'Missing workspace dependency ' + path)
    assert.ok(!login.has(path), 'Login eagerly imports private workspace asset ' + path)
  }
  const incremental = workspace.difference(login)
  return { byGroup, collect, measure, startup, login, incremental, controllers, protectedFiles }
}
