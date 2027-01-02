// Keep the catalog response in flight only until the failure assertions have run.
// Every request originates in the real page. Only H070 is altered, to deliver an empty index for another epoch.
import assert from 'node:assert/strict'
import { narrow, button, pair, check } from './registry_fixture.mjs'
import { client, ids, one, latest, completeIndex, until, stage } from './interaction_pair.mjs'

async function run(p) {
  const { page, dock, thread, epoch, device, target } = p
  const inScope = (data) => data.targetId === target && data.epoch === epoch
  const row = (data) => data.threads.find((entry) => entry.id === thread)
  const prior = page.waitForResponse(async (r) => {
    if (!r.ok() || !r.url().startsWith(p.base + '/threads?')) return false
    const data = await r.json()
    return inScope(data) && row(data)?.needsAttention === false
  })
  await stage('retire')
  await completeIndex(p, (s) => !s.items.length)
  await dock.waitFor({ state: 'detached' })
  await (await prior).finished()
  await p.row.waitFor()
  await p.dot.waitFor({ state: 'detached' })

  const pending = p.base + '/pending'
  const active = p.base + '/active-threads'
  const hold = async (url) => {
    let captured
    const release = Promise.withResolvers()
    await page.route(url, async (route) => {
      if (captured) return route.fallback()
      captured = route
      await release.promise
    })
    return async () => {
      const route = await until(() => captured)
      const request = route.request()
      assert.ok(request.method() === 'GET' && request.headers()['x-rc-device'] === device)
      const response = await route.fetch({ maxRedirects: 0, maxRetries: 0 })
      const data = await response.json()
      assert.ok(response.ok() && inScope(data))
      const deliver = async (json) => {
        try {
          await route.fulfill(json ? { json } : { response })
        } finally {
          release.resolve()
        }
      }
      return { data, deliver }
    }
  }
  const nextCatalog = await hold(active)
  await stage('draft')
  const item = one((await latest(p, (r) => r.method === 'item/tool/requestUserInput')).pending)
  const matches = (data) =>
    data.complete &&
    inScope(data) &&
    one(data.items)?.threadId === thread &&
    one(one(data.items).pendingKeys) === item.key
  await completeIndex(p, matches)
  const field = dock.locator('.question input')
  const submit = button(dock, '提交答案')
  if (!(await field.isVisible())) await p.activate(dock.locator('.interaction-banner-main'))
  const draft = 'retain synthetic note'
  await field.fill(draft)
  const ready = async (blocked) =>
    (await p.dot.isVisible()) &&
    (await field.isVisible()) &&
    (await field.inputValue()) === draft &&
    (await submit.isDisabled()) === blocked &&
    !ids.size &&
    !p.outgoing.length &&
    !p.writes.some((url) => url.endsWith('/responses'))
  await until(() => ready(false))
  const nextIndex = await hold(pending)
  const [catalog, index] = await Promise.all([nextCatalog(), nextIndex()])
  assert.ok(row(catalog.data)?.needsAttention && one(row(catalog.data).pendingKeys) === item.key)
  assert.ok(matches(index.data))
  const alert = page.getByRole('alert').filter({ hasText: '待处理列表未更新' })
  try {
    await index.deliver({ ...index.data, epoch: 'fixture-elsewhere', items: [] })
    await until(() => submit.isDisabled())
    check(
      'W18-795.catalog',
      await ready(true),
      '前页目录无待办，新目录已返回但暂扣交付。H070 受控换代后原题、红点、草稿均保留，禁止提交',
    )
    check(
      'W18-797.catalog',
      !(await alert.count()) && (await ready(true)),
      '新目录仍在途，首次索引异常未显示累计故障警报，红点仍在',
    )
  } finally {
    await catalog.deliver()
  }
  await completeIndex(p, matches)
  await until(() => submit.isEnabled())
  check(
    'W18-799.catalog',
    (await ready(false)) && !(await alert.count()),
    '放行原目录，后续正常索引恢复提交资格，原草稿保留且没有响应写入',
  )
  await stage('end')
  await completeIndex(p, (s) => !s.items.length)
  await dock.waitFor({ state: 'detached' })
  await p.dot.waitFor({ state: 'detached' })
  check('FE7.index.lag.end', !ids.size && !p.outgoing.length, '合成端解决原题，完整索引移除红点，未提交答案')
}
await pair(() => client(narrow, run))
