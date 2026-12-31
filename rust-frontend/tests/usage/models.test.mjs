import assert from 'node:assert/strict'
import test from 'node:test'
import { component } from '../fixtures/component.mjs'
import { withWorkspaceFixture } from '../workspace/fixture.mjs'
import { loginWorkspace } from '../workspace/login.mjs'

const phone = { width: 320, height: 515 }
const base = '/api/v2/targets/test/threads/one'
const catalogs = {
  models: {
    available: true,
    items: [
      { model: 'base' },
      {
        model: 'second',
        displayName: '候选'.repeat(55),
        defaultReasoningEffort: 'low',
        supportedReasoningEfforts: [{ reasoningEffort: 'low' }],
        serviceTiers: [{ id: 'priority' }],
      },
    ],
  },
  profiles: {
    current: null,
    items: [
      { id: 'named', allowed: true },
      { id: 'restricted', allowed: false },
    ],
  },
}
const button = (root, name) => root.getByRole('button', { name, exact: true })
async function setup(t, mode = {}) {
  const page = await component(t, phone, { hasTouch: true })
  page.setDefaultTimeout(6000)
  const requests = []
  await page.route('**/api/**', (route) => {
    const req = route.request()
    const url = new URL(req.url())
    requests.push([req.method(), url.pathname + url.search, req.postData()])
    return route.fulfill({ json: url.pathname.endsWith('/models') ? catalogs.models : catalogs.profiles })
  })
  await page.evaluate(
    async ({ mode, catalogs, base }) => {
      await import('/src/style.css')
      await import('/src/shared/styles/theme.css')
      await import('/src/workspace-ui.css')
      const { createApp, h, reactive } = window.Vue
      const { loadModelSettings } = await import('/src/features/models/index.ts')
      const { default: Dialog } = await loadModelSettings()
      const { standaloneCatalogKey } = await import('/src/ports/models.ts')
      const { standaloneCatalogs } = await import('/src/adapters/v2/modelCatalogs.ts')
      const { bindSessionDevice } = await import('/src/adapters/http/client.ts')
      const reads = [],
        writes = []
      const read = (key) => (signal) => {
        reads.push(key)
        if (mode[key] === 'throw') throw new Error('读取失败 ' + key)
        if (mode[key] === 'reject') return Promise.reject(null)
        const result = mode.response?.[key] ?? catalogs[key]
        return Promise.resolve(mode[key] === 'empty' ? { ...result, items: [] } : result)
      }
      const thread = { id: 'one', model: 'base', needsAttention: false, ...mode.thread }
      const props = reactive({ thread, canChange: true })
      window.state = { props, writes, reads, closed: 0, replace: () => bindSessionDevice('fixture', true) }
      if (mode.base) {
        if (!mode.anonymous) bindSessionDevice('fixture')
        props.base = mode.base
        props.mutate = async (...args) => writes.push(args)
      } else {
        props.readModels = read('models')
        props.readProfiles = read('profiles')
        if (!mode.unavailable)
          props.applySettings = async (command) => {
            writes.push(command)
            if (mode.hold)
              await new Promise((resolve) => {
                state.done = resolve
              })
          }
      }
      const app = createApp({ render: () => h(Dialog, { ...props, onClose: () => state.closed++ }) })
      app.provide(standaloneCatalogKey, standaloneCatalogs)
      app.mount('#app')
    },
    { mode, catalogs, base },
  )
  const dialog = page.getByRole('dialog')
  await dialog.waitFor()
  await dialog.getByText('读取原生配置…').waitFor({ state: 'hidden', timeout: 1800 })
  const select = (name) => dialog.getByRole('combobox', { name, exact: true })
  return {
    page,
    requests,
    dialog,
    model: select('模型'),
    effort: select('推理强度'),
    profile: select('后续轮次权限模式'),
    fast: dialog.getByRole('switch', { name: 'Fast' }),
    save: button(dialog, '应用模型'),
    apply: button(dialog, '应用权限模式'),
    result: () => page.evaluate(() => [state.reads, state.writes, state.closed]),
  }
}

test('W20-133 a synchronous model read failure leaves the allowed named profile independently applicable', async (t) => {
  const { model, profile, dialog, apply, save, result } = await setup(t, { models: 'throw' })
  assert.equal(await dialog.getByRole('alert').innerText(), '读取失败 models')
  assert.ok((await model.isDisabled()) && (await save.isDisabled()))
  await profile.selectOption('named')
  assert.ok(await apply.isEnabled())
  await apply.tap()
  assert.deepEqual(await result(), [
    ['models', 'profiles'],
    [{ kind: 'permissions', permissions: 'named' }],
    1,
  ])
})
test('W20-134 a synchronous profile read failure leaves supported model and effort available without any permission field', async (t) => {
  const { model, profile, dialog, apply, save, result } = await setup(t, { profiles: 'throw' })
  assert.equal(await dialog.locator('.error').innerText(), '读取失败 profiles')
  assert.ok((await profile.isDisabled()) && (await apply.isDisabled()))
  await model.selectOption('second')
  await save.tap()
  assert.deepEqual(await result(), [
    ['models', 'profiles'],
    [{ kind: 'settings', model: 'second', effort: 'low' }],
    1,
  ])
})
test('W20-135 both non-standard directory errors keep separate fallbacks with no fabricated selections', async (t) => {
  const { dialog, model, profile, apply, save, result } = await setup(t, {
    profiles: 'reject',
    models: 'reject',
  })
  assert.deepEqual(await dialog.locator('.error').allTextContents(), ['模型目录不可用。', '权限模式不可用。'])
  assert.ok(
    (await model.isDisabled()) &&
      (await profile.isDisabled()) &&
      (await apply.isDisabled()) &&
      (await save.isDisabled()),
  )
  assert.deepEqual(await result(), [['models', 'profiles'], [], 0])
})
test('W20-136/177 empty catalogs retain the historical model and report an unknown profile without commands', async (t) => {
  const { dialog, model, profile, apply, save, fast, effort, result } = await setup(t, {
    models: 'empty',
    profiles: 'empty',
  })
  assert.deepEqual(
    await Promise.all([model, profile, apply, save, fast, effort].map((x) => x.isDisabled())),
    Array(6).fill(true),
  )
  assert.equal(await model.locator('option:checked').innerText(), 'base（目录未提供）')
  assert.ok(await dialog.getByText('当前权限模式：未知', { exact: true }).isVisible())
  assert.equal(await profile.inputValue(), '')
  assert.deepEqual(await result(), [['models', 'profiles'], [], 0])
})
test('W20-139 a long option keeps fields and actions reachable in a 320px touch viewport', async (t) => {
  const { dialog, model, profile, save, result } = await setup(t)
  await model.selectOption('second')
  await profile.selectOption('named')
  const fields = await dialog.evaluate((el) => {
    const rect = el.getBoundingClientRect()
    return [
      rect.left >= 0,
      rect.right <= innerWidth,
      rect.top >= 0,
      rect.bottom <= innerHeight,
      ...[...el.querySelectorAll('select,button')].map((node) => {
        const box = node.getBoundingClientRect()
        return box.width > 0 && box.left >= rect.left && box.right <= rect.right
      }),
    ]
  })
  assert.ok(fields.length > 10 && fields.every(Boolean))
  assert.equal(await model.evaluate((el) => getComputedStyle(el).fontSize), '16px')
  assert.ok(await save.isEnabled())
  await button(dialog, '关闭').tap()
  assert.deepEqual(await result(), [['models', 'profiles'], [], 1])
})
test('W20-140/141/210/211 standalone scoped reads and PATCH callbacks have exact paths, methods and disjoint bodies', async (t) => {
  const { model, profile, save, apply, result, requests, fast } = await setup(t, { base })
  assert.deepEqual(requests.sort(), [
    ['GET', base + '/models', null],
    ['GET', base + '/permission-profiles', null],
  ])
  await model.selectOption('second')
  await fast.click()
  await profile.selectOption('named')
  await save.click()
  assert.deepEqual(await result(), [
    [],
    [[base + '/settings', { model: 'second', effort: 'low', serviceTier: 'priority' }, 'PATCH']],
    1,
  ])
  await apply.click()
  assert.deepEqual(await result(), [
    [],
    [
      [base + '/settings', { model: 'second', effort: 'low', serviceTier: 'priority' }, 'PATCH'],
      [base + '/settings', { permissions: 'named' }, 'PATCH'],
    ],
    2,
  ])
  assert.equal(requests.length, 2)
})
test('W20-140/141 an absent authenticated device or invalid API base cannot issue a private catalog request', async (t) => {
  for (const mode of [{ base, anonymous: true }, { base: '/invalid/threads/one' }]) {
    const { save, apply, requests, result, dialog } = await setup(t, mode)
    assert.deepEqual(requests, [])
    assert.ok((await save.isDisabled()) && (await apply.isDisabled()))
    assert.deepEqual(
      await dialog.locator('.error').allTextContents(),
      Array(2).fill(mode.anonymous ? '登录会话已变化。' : '不支持的 API 路径。'),
    )
    assert.deepEqual(await result(), [[], [], 0])
  }
})
test('W20-210/211 after device replacement a standalone callback cannot write from a previously accepted catalog', async (t) => {
  const { model, profile, save, apply, fast, page, result } = await setup(t, { base })
  await model.selectOption('second')
  await profile.selectOption('named')
  assert.ok((await save.isEnabled()) && (await apply.isEnabled()))
  await fast.tap()
  assert.equal(await fast.getAttribute('aria-checked'), 'true')
  await page.evaluate(() => state.replace())
  await save.dispatchEvent('click')
  await apply.dispatchEvent('click')
  assert.deepEqual(await result(), [[], [], 0])
  assert.ok(await fast.isDisabled())
  assert.equal(await fast.getAttribute('aria-checked'), 'false')
  assert.equal(await model.inputValue(), '')
  assert.ok((await save.isDisabled()) && (await apply.isDisabled()))
})
test('W20-187/188 uncertain pending requests disable both commands and Fast even when the warning is muted', async (t) => {
  const { model, profile, save, apply, fast, page, dialog, result } = await setup(t, {
    thread: { pendingUncertain: true },
  })
  await model.selectOption('second')
  await profile.selectOption('named')
  const reason = dialog.getByText('请先处理实际待交互请求，无法通过更改权限跳过审批。', { exact: true })
  assert.ok(await reason.isVisible())
  for (const [muted, uncertain] of [
    [false, true],
    [true, true],
    [true, false],
  ]) {
    await page.evaluate(
      ([m, u]) => {
        state.props.muted = m
        Object.assign(state.props.thread, { pendingUncertain: u, needsAttention: !u })
      },
      [muted, uncertain],
    )
    assert.equal(await reason.count(), Number(!muted))
    for (const action of [save, apply, fast]) {
      assert.ok(await action.isDisabled())
      await action.evaluate((el) => el.click())
    }
    assert.deepEqual(await result(), [['models', 'profiles'], [], 0])
  }
  await page.evaluate(() => {
    state.props.thread.needsAttention = false
  })
  assert.ok((await save.isEnabled()) && (await apply.isEnabled()) && (await fast.isEnabled()))
  assert.deepEqual(await result(), [['models', 'profiles'], [], 0])
})
test('W20-212 standalone form without a write port retains choices and stays open after a rejected submission', async (t) => {
  const { model, profile, save, apply, dialog, result } = await setup(t, { unavailable: true })
  await model.selectOption('second')
  await profile.selectOption('named')
  for (const action of [save, apply]) {
    await action.tap()
    assert.equal(await dialog.getByRole('alert').innerText(), '设置接口不可用。')
    assert.equal(await model.inputValue(), 'second')
    assert.equal(await profile.inputValue(), 'named')
    assert.deepEqual(await result(), [['models', 'profiles'], [], 0])
  }
})
test('W20-010 a disconnected status is explicit and cannot open a model dialog', async (t) => {
  const page = await component(t)
  await page.evaluate(async () => {
    const { SessionStatusBar: Bar } = await import('/src/features/models/index.ts')
    const { createApp, h } = window.Vue
    window.opened = []
    createApp({
      render: () =>
        h(Bar, {
          thread: { id: 'one' },
          fields: ['connection', 'model', 'permission'],
          limits: null,
          quotaStale: false,
          connected: false,
          canOpenSettings: false,
          onOpen: (name) => opened.push(name),
        }),
    }).mount('#app')
  })
  assert.equal(await page.getByText('连接不可用', { exact: true }).count(), 1)
  for (const name of ['模型与权限：模型未知', '权限 未知，选择权限模式']) {
    const entry = button(page, name)
    assert.ok(await entry.isDisabled())
    await entry.evaluate((el) => el.click())
  }
  assert.deepEqual(await page.evaluate(() => opened), [])
})
test('W20-129/130/137 the first open loads the model settings chunk once and requests each scoped catalog once per visit', () =>
  withWorkspaceFixture(async (ctx) => {
    const { page, sessionRow } = ctx
    const assets = [],
      reads = []
    page.on('request', (req) => {
      const url = new URL(req.url())
      if (/\/assets\/ModelPermissionsDialog-[^/]+\.js$/.test(url.pathname)) assets.push(req.method())
      if (/\/(?:models|permission-profiles)$/.test(url.pathname)) reads.push([req.method(), url.pathname])
    })
    ctx.updateAttention(false, undefined, false)
    await loginWorkspace(ctx)
    await sessionRow('项目 A').click()
    const entry = button(page, '模型与权限：fixture-model')
    await entry.waitFor()
    assert.deepEqual([assets, reads], [[], []])
    for (const n of [1, 2]) {
      await entry.press('Enter')
      const dialog = page.getByRole('dialog', { name: '模型与权限设置' })
      await dialog.locator('option[value="fixture-next"]').waitFor({ state: 'attached' })
      await dialog.locator('option[value="fixture-narrow"]').waitFor({ state: 'attached' })
      assert.deepEqual(assets, ['GET'])
      const root = '/api/v2/targets/east/threads/shared'
      assert.deepEqual(
        reads.slice().sort(),
        Array.from({ length: n }, () => [
          ['GET', root + '/models'],
          ['GET', root + '/permission-profiles'],
        ])
          .flat()
          .sort(),
      )
      await button(dialog, '关闭').click()
      await dialog.waitFor({ state: 'detached' })
    }
    assert.deepEqual([ctx.commandWrites, ctx.settingsWrites], [[], []])
  }))

test('W20-050/201/227 a retired dialog ignores a late confirmation and cannot reuse its previous model', async (t) => {
  const { page, model, save, dialog, result } = await setup(t, { hold: true })
  await model.selectOption('second')
  await save.click()
  assert.ok(await save.isDisabled())
  await page.evaluate(async () => {
    state.props.thread = { id: 'two', needsAttention: false }
    await window.Vue.nextTick()
    state.done()
  })
  assert.equal(await dialog.getByRole('alert').innerText(), '会话已变化，请重新打开设置。')
  assert.ok((await model.isDisabled()) && (await save.isDisabled()))
  assert.equal(await model.inputValue(), '')
  await save.dispatchEvent('click')
  assert.deepEqual(await result(), [
    ['models', 'profiles'],
    [{ kind: 'settings', model: 'second', effort: 'low' }],
    0,
  ])
})

for (const [label, profiles] of [
  ['a truthy non-boolean policy flag', [{ id: 'named', allowed: 'false' }]],
  [
    'conflicting policies for the same name',
    [
      { id: 'named', allowed: false },
      { id: 'named', allowed: true },
    ],
  ],
]) {
  test('W20-134 malformed profile catalog rejects ' + label + ' without losing valid models', async (t) => {
    const { dialog, profile, apply, save, result } = await setup(t, {
      response: { profiles: { current: null, items: profiles } },
    })
    if (await profile.isEnabled()) await profile.selectOption({ index: profiles.length })
    await apply.dispatchEvent('click')
    assert.deepEqual(await result(), [['models', 'profiles'], [], 0])
    assert.ok((await profile.isDisabled()) && (await apply.isDisabled()))
    assert.equal(await dialog.locator('.error').innerText(), '权限模式不可用。')
    assert.ok(await save.isEnabled())
  })
}
test('W20-133 malformed model catalog cannot submit unavailable entries while a named profile works', async (t) => {
  const { model, save, profile, apply, result } = await setup(t, {
    response: { models: { available: false, items: [{ model: 'base' }] } },
  })
  await save.dispatchEvent('click')
  assert.deepEqual(await result(), [['models', 'profiles'], [], 0])
  assert.ok((await model.isDisabled()) && (await save.isDisabled()))
  await profile.selectOption('named')
  assert.ok(await apply.isEnabled())
})

test('W20-208 a non-Error result keeps one submitted choice and the open form without automatic replay', async (t) => {
  const { page, dialog, model, save, result } = await setup(t)
  await page.evaluate(() => {
    state.props.applySettings = async (command) => {
      state.writes.push(command)
      return Promise.reject(null)
    }
  })
  await model.selectOption('second')
  await save.tap()
  const note = dialog.getByRole('alert')
  await note.waitFor()
  assert.equal(await note.innerText(), '设置未确认。')
  assert.equal(await model.inputValue(), 'second')
  assert.ok(await dialog.isVisible())
  await page.evaluate(() => window.dispatchEvent(new Event('focus')))
  assert.deepEqual(await result(), [
    ['models', 'profiles'],
    [{ kind: 'settings', model: 'second', effort: 'low' }],
    0,
  ])
})

test('INT-036 keeps valid models alongside missing or blank identifiers and falls back to the ID', async (t) => {
  const items = [
    {},
    { model: '' },
    { model: '   ' },
    { model: 'base' },
    { model: 'valid', displayName: '  ' },
  ]
  const { model, save, result } = await setup(t, { response: { models: { available: true, items } } })
  assert.deepEqual(await model.locator('option').allTextContents(), ['请选择模型', 'base', 'valid'])
  await model.selectOption('valid')
  await save.tap()
  assert.deepEqual(await result(), [['models', 'profiles'], [{ kind: 'settings', model: 'valid' }], 1])
})
