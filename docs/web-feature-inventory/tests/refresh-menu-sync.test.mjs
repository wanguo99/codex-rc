import { active, assert, button, component, test } from './harness.mjs'
import { gone, tick, workbench } from './workbench.mjs'

const order = 'pin rename mute copyId search details plan goal children copyResume unarchive delete'.split(
  ' ',
)
const defaults = ['plan', 'goal', 'children', 'copyResume']
const route = '**/api/v2/appearance'
const first = () => ({
  revision: 2,
  settings: { sessionMenuActions: ['search'], sessionMenuOrder: [...order] },
})
const open = async ({ page: p, open, menu }) => {
  await open()
  await button(p, '当前会话更多操作').click()
  await menu.waitFor()
  return menu.locator('.session-menu-editor')
}
const ids = (locator) =>
  locator.locator('[data-action]').evaluateAll((nodes) => nodes.map((n) => n.dataset.action))
const read = async ({ page: p, controls }, revision) => {
  const loaded = p.waitForResponse(
    (r) => r.request().method() === 'GET' && r.url().endsWith('/api/v2/appearance'),
  )
  controls.eventSocket.send(JSON.stringify({ type: 'mutes.changed', schemaVersion: 2, revision }))
  await loaded
  await tick(p)
}

test('本机缓存两区分别校验，空常用有效，全量顺序必须完整且不重复', async (t) => {
  const p = await component(t)
  const values = await p.evaluate(async (order) => {
    const { loadAppearance, defaults, saveAppearance } = await import('/src/appearance.ts')
    const choose = (v) => [v.sessionMenuActions, v.sessionMenuOrder]
    const local = (actions, order) => {
      localStorage.setItem(
        'fixture.preferences',
        JSON.stringify({ sessionMenuActions: actions, sessionMenuOrder: order }),
      )
      return choose(loadAppearance('fixture.preferences'))
    }
    const initial = defaults()
    const saved = { ...initial, sessionMenuActions: [], sessionMenuOrder: [...order].reverse() }
    saveAppearance(saved, 'fixture.preferences')
    const persisted = choose(loadAppearance('fixture.preferences'))
    initial.sessionMenuActions.pop()
    initial.sessionMenuOrder.pop()
    return [
      choose(defaults()),
      persisted,
      local(['unarchive', 'delete'], order),
      ...[undefined, 17, ['search', 'search'], ['not-available']].map((x) => local(x, order)),
      ...[[], order.slice(1), [...order.slice(1), order[1]], [...order.slice(1), 'unknown'], 'pin'].map((x) =>
        local(['goal'], x),
      ),
    ]
  }, order)
  // CHECK refresh-menu-cache-valid
  assert.deepEqual(values.slice(0, 3), [
    [defaults, order],
    [[], [...order].reverse()],
    [['unarchive', 'delete'], order],
  ])
  // CHECK refresh-menu-cache-invalid-common
  assert.deepEqual(values.slice(3, 7), Array(4).fill([defaults, order]))
  // CHECK refresh-menu-cache-invalid-order
  assert.deepEqual(values.slice(7), Array(5).fill([['goal'], order]))
})

test('设置面板保存原菜单，恢复默认只改编辑副本，保存后重置两区', async () => {
  const personal = {
    revision: 4,
    settings: { sessionMenuActions: [], sessionMenuOrder: [...order].reverse() },
  }
  await workbench(
    async ({ page: p }) => {
      await button(p, '系统设置').click()
      const dialog = p.getByRole('dialog', { name: '系统设置', exact: true })
      const save = async () => {
        const response = p.waitForResponse(
          (r) => r.request().method() === 'PUT' && r.url().endsWith('/api/v2/appearance'),
        )
        await button(dialog, '保存设置').click()
        const sent = (await response).request().postDataJSON()
        await dialog.getByText('已保存', { exact: true }).waitFor()
        return sent
      }
      const keep = await save()
      // CHECK refresh-menu-settings-save
      assert.deepEqual(
        [keep.revision, keep.settings.sessionMenuActions, keep.settings.sessionMenuOrder],
        [4, [], [...order].reverse()],
      )
      await button(dialog, '恢复默认').click()
      // CHECK refresh-menu-settings-default
      assert.deepEqual(
        [personal.revision, personal.settings.sessionMenuActions, personal.settings.sessionMenuOrder],
        [5, [], [...order].reverse()],
      )
      const restored = await save()
      // CHECK refresh-menu-settings-default-commit
      assert.deepEqual(
        [restored.revision, restored.settings.sessionMenuActions, restored.settings.sessionMenuOrder],
        [5, defaults, order],
      )
      assert.equal(personal.revision, 6)
    },
    { personal },
  )
})

test('首次默认也会写入，后续同值跳过写入，成功后更新账号和工作区的设备缓存', async () => {
  const personal = { revision: 0, settings: null }
  await workbench(
    async (ctx) => {
      const { page: p, menu } = ctx
      const editor = await open(ctx)
      const writes = []
      p.on('request', (req) => {
        if (req.method() === 'PUT' && req.url().endsWith('/api/v2/appearance'))
          writes.push(req.postDataJSON())
      })
      for (const name of ['编辑常用操作', '编辑常用操作', '排序全部操作']) {
        const entry = button(menu, name)
        await entry.click()
        await button(editor, '保存').click()
        await gone(editor)
        await active(entry)
        // CHECK refresh-menu-confirmed-current
        assert.equal(writes.length, 1)
        assert.equal(personal.revision, 1)
      }
      // CHECK refresh-menu-first-commit
      assert.deepEqual(
        [writes[0].revision, personal.settings.sessionMenuActions, personal.settings.sessionMenuOrder],
        [0, defaults, order],
      )
      const cached = await p.evaluate(() =>
        Object.keys(localStorage)
          .filter((k) => k.startsWith('codex-rc.workspace.appearance.v1:'))
          .map((k) => {
            const v = JSON.parse(localStorage.getItem(k))
            return [v.sessionMenuActions, v.sessionMenuOrder]
          }),
      )
      // CHECK refresh-menu-store
      assert.deepEqual(cached, [[defaults, order]])
    },
    { personal },
  )
})

test('菜单可见期间 E08 按修订号重读，同版事件不重复刷新，两区即时重排', async () => {
  const personal = first()
  await workbench(
    async (ctx) => {
      const { menu, controls, page: p } = ctx
      await open(ctx)
      const seen = []
      await p.route(route, (route) => {
        seen.push(route.request().method())
        return route.fallback()
      })
      personal.settings = { sessionMenuActions: ['rename', 'search'], sessionMenuOrder: [...order].reverse() }
      await read(ctx, ++personal.revision)
      await button(menu.locator('.interactions'), '重命名').waitFor()
      // CHECK refresh-menu-sync-event
      assert.deepEqual(await ids(menu.locator('.all-actions')), ['delete', 'copyResume', 'children', 'goal'])
      assert.deepEqual(await ids(menu.locator('.interactions')), ['rename', 'search'])
      for (const revision of [3, 2, 1])
        controls.eventSocket.send(JSON.stringify({ type: 'mutes.changed', schemaVersion: 2, revision }))
      await tick(p)
      // CHECK refresh-menu-sync-dedup
      assert.deepEqual(seen, ['GET'])
      assert.equal(personal.revision, 3)
    },
    { personal },
  )
})

for (const key of ['sessionMenuActions', 'sessionMenuOrder']) {
  const common = key === 'sessionMenuActions'
  const entry = common ? '编辑常用操作' : '排序全部操作'
  const edit = common ? '添加复制会话 ID' : '下移置顶会话'
  const local = common ? ['search', 'copyId'] : ['rename', 'pin', ...order.slice(2)]
  const incoming = common ? ['mute'] : [...order].reverse()
  test(entry + '中接到不同修订时保留本地编辑，阻止覆盖，取消后采用远端值', async () => {
    const personal = first()
    await workbench(
      async (ctx) => {
        const { menu } = ctx
        const editor = await open(ctx)
        await button(menu, entry).click()
        await button(editor, edit).click()
        personal.settings[key] = incoming
        await read(ctx, ++personal.revision)
        await editor.getByRole('alert').waitFor()
        // CHECK refresh-menu-conflict-active
        assert.ok(await button(editor, '保存').isDisabled())
        assert.deepEqual(await ids(editor), local)
        assert.match(await editor.getByRole('alert').innerText(), /草稿已保留/)
        await button(editor, '取消').click()
        await button(menu, entry).click()
        await editor.waitFor()
        // CHECK refresh-menu-conflict-reopen
        assert.deepEqual(await ids(editor), incoming)
        assert.equal(personal.revision, 3)
        assert.equal(await editor.getByRole('alert').count(), 0)
      },
      { personal },
    )
  })
  test(entry + '跨端编辑另一区时保留变更与最新勿扰，保存带最新版本并只替换本区', async () => {
    const personal = first()
    await workbench(
      async (ctx) => {
        const { page: p, menu } = ctx
        const editor = await open(ctx)
        await button(menu, entry).click()
        await button(editor, edit).click()
        const other = common ? 'sessionMenuOrder' : 'sessionMenuActions'
        const remote = common ? [...order].reverse() : ['delete']
        const muted = [{ target: 'west', threadId: 'shared' }]
        personal.settings[other] = remote
        personal.settings.mutedSessions = muted
        await read(ctx, ++personal.revision)
        const done = p.waitForResponse(
          (r) => r.request().method() === 'PUT' && r.url().endsWith('/api/v2/appearance'),
        )
        await button(editor, '保存').click()
        const sent = (await done).request().postDataJSON()
        await gone(editor)
        // CHECK refresh-menu-sync-other
        assert.deepEqual(
          [sent.revision, sent.settings[key], sent.settings[other], sent.settings.mutedSessions],
          [3, local, remote, muted],
        )
        assert.equal(personal.revision, 4)
        assert.ok(!('sessionSort' in sent.settings))
      },
      { personal },
    )
  })
}

test('读取尚在途时保存锁定编辑器，读取后始值有变则不发 PUT 并复核一次', async () => {
  const personal = first()
  await workbench(
    async (ctx) => {
      const { page: p, menu } = ctx
      const editor = await open(ctx)
      await button(menu, '编辑常用操作').click()
      await button(editor, '添加复制会话 ID').click()
      const requests = []
      const gate = Promise.withResolvers(),
        started = Promise.withResolvers()
      await p.route(route, async (route) => {
        requests.push(route.request().method())
        started.resolve()
        await gate.promise
        await route.fallback()
      })
      await p.evaluate(() => window.dispatchEvent(new Event('focus')))
      await started.promise
      try {
        await button(editor, '保存').click()
        await button(editor, '保存中…').waitFor()
        // CHECK refresh-menu-save-lock
        assert.ok(await button(menu, '关闭会话管理').isDisabled())
        assert.ok(await button(editor, '取消').isDisabled())
        assert.ok(await button(editor, '恢复默认').isDisabled())
        assert.equal(await editor.locator('button:enabled').count(), 0)
        await editor.dispatchEvent('keydown', {
          key: 'Escape',
          code: 'Escape',
          bubbles: true,
          cancelable: true,
        })
        await p.mouse.click(2, 2)
        assert.ok(await editor.isVisible())
        assert.deepEqual(requests, ['GET'])
        personal.settings.sessionMenuActions = ['mute']
        personal.revision++
      } finally {
        gate.resolve()
      }
      await button(editor, '保存').waitFor()
      // CHECK refresh-menu-save-read-race
      assert.deepEqual(requests, ['GET', 'GET'])
      assert.deepEqual(await ids(editor), ['search', 'copyId'])
      assert.ok(await button(editor, '保存').isDisabled())
      assert.match(await editor.getByRole('alert').innerText(), /草稿已保留/)
    },
    { personal },
  )
})

for (const outcome of ['same', 'different', 'rejected', 'unchanged']) {
  test('菜单提交未获确认后的单次核对 ' + outcome, async () => {
    const personal = first()
    await workbench(
      async (ctx) => {
        const { page: p, menu } = ctx
        const editor = await open(ctx)
        const entry = button(menu, '编辑常用操作')
        await entry.click()
        await button(editor, '添加复制会话 ID').click()
        const requests = []
        await p.route(route, async (route) => {
          const method = route.request().method()
          requests.push(method)
          if (method === 'PUT') {
            if (outcome === 'same' || outcome === 'different') {
              personal.revision++
              personal.settings.sessionMenuActions = outcome === 'same' ? ['search', 'copyId'] : ['details']
            }
            if (outcome === 'different')
              return route.fulfill({ status: 409, json: { detail: 'fixture conflict' } })
            return route.abort()
          }
          if (outcome === 'rejected')
            return route.fulfill({ status: 400, json: { detail: 'fixture rejected' } })
          await route.fallback()
        })
        await button(editor, '保存').click()
        if (outcome === 'same') {
          await gone(editor)
          await active(entry)
          // CHECK refresh-menu-reconcile-match
          assert.deepEqual(await ids(menu.locator('.interactions')), ['search', 'copyId'])
        } else {
          await editor.getByRole('alert').waitFor()
          await button(editor, '保存').waitFor()
          // CHECK refresh-menu-reconcile-missed
          assert.deepEqual(await ids(editor), ['search', 'copyId'])
          const error = await editor.getByRole('alert').innerText()
          if (outcome === 'different') {
            // CHECK refresh-menu-reconcile-conflict
            assert.match(error, /草稿已保留/)
            assert.ok(await button(editor, '保存').isDisabled())
          } else if (outcome === 'rejected') {
            // CHECK refresh-menu-reconcile-rejected
            assert.match(error, /个人设置同步失败/)
            assert.ok(await button(editor, '保存').isEnabled())
          } else {
            // CHECK refresh-menu-reconcile-no-confirmation
            assert.match(error, /菜单未确认保存/)
            assert.ok(await button(editor, '保存').isEnabled())
          }
        }
        // CHECK refresh-menu-reconcile-once
        assert.deepEqual(requests, ['PUT', 'GET'])
        assert.equal(personal.revision, 2 + Number(outcome === 'same' || outcome === 'different'))
      },
      { personal },
    )
  })
}
