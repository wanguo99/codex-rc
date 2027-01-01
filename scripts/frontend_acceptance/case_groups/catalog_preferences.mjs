import { check } from './check.mjs'

async function activate(control, method) {
  if (method === 'tap') return control.tap()
  if (method === 'click') return control.click()
  await control.focus()
  return control.press(method)
}

// Use actual workspace controls and the fixture's v2 receipts for every key.
// A component emit on its own cannot establish whether a preference was saved.
export async function preferences(ctx, archive, mobile, open, button, all, common) {
  const { page, menu, preferenceWrites, preferences, commandWrites, lifecycleWrites } = ctx
  const target = archive ? 'west' : 'east'
  const other = archive ? 'east' : 'west'
  const threadId = archive ? 'created-1' : 'shared'
  // All actions and favorites each run with click, tap, Enter and Space.
  const pin = archive
    ? [
        {
          click: ['W09-081', 'W09-082'],
          tap: ['W09-132', 'W09-133'],
          Enter: ['W09-175', 'W09-180'],
          Space: ['W09-176', 'W09-181'],
        },
        {
          click: ['W09-177', 'W09-182'],
          tap: ['W09-185', 'W09-186'],
          Enter: ['W09-178', 'W09-183'],
          Space: ['W09-179', 'W09-184'],
        },
      ]
    : [
        {
          click: ['W09-077', 'W09-078'],
          tap: ['W09-079', 'W09-080'],
          Enter: ['W09-163', 'W09-168'],
          Space: ['W09-164', 'W09-169'],
        },
        {
          click: ['W09-165', 'W09-170'],
          tap: ['W09-173', 'W09-174'],
          Enter: ['W09-166', 'W09-171'],
          Space: ['W09-167', 'W09-172'],
        },
      ]
  const mute = [
    {
      click: ['W09-088', 'W09-089'],
      tap: ['W09-090', 'W09-091'],
      Enter: ['W09-187', 'W09-192'],
      Space: ['W09-188', 'W09-193'],
    },
    {
      click: ['W09-189', 'W09-194'],
      tap: ['W09-197', 'W09-198'],
      Enter: ['W09-190', 'W09-195'],
      Space: ['W09-191', 'W09-196'],
    },
  ]
  const personal = []
  const log = (req) => {
    if (req.method() === 'PUT' && req.url().endsWith('/appearance'))
      personal.push(req.postDataJSON().settings.mutedSessions)
  }
  page.on('request', log)
  try {
    for (const section of [0, 1]) {
      for (const method of mobile ? ['tap'] : ['click', 'Enter', 'Space']) {
        for (const value of [true, false]) {
          if (!(await menu.isVisible())) await open()
          const region = section === 0 ? await all(menu) : common(menu)
          const current = preferences[target]
          const revision = current.revision
          const start = preferenceWrites.length
          const untouched = personal.length
          await activate(button(region, value ? '置顶会话' : '取消置顶'), method)
          await menu.waitFor({ state: 'hidden' })
          const pinned = page.locator('.thread-entry.pinned')
          await pinned.waitFor({ state: value ? 'attached' : 'detached' })
          const writes = preferenceWrites
            .slice(start)
            .map(({ target, body }) => [target, body.connectionEpoch, body.revision, body.data.pins])
          const ids = value ? [threadId] : []
          check(
            pin[section][method][Number(!value)],
            [
              await menu.isVisible(),
              await pinned.count(),
              writes,
              current.data.pins,
              current.revision,
              preferences[other].data.pins,
              personal.length - untouched,
              commandWrites.length,
              lifecycleWrites.length,
            ],
            [
              false,
              Number(value),
              [[target, ctx.versions[target].epoch, revision, ids]],
              ids,
              revision + 1,
              [],
              0,
              0,
              0,
            ],
          )
        }
        if (archive) continue
        await open()
        const regions = [await all(menu), common(menu)]
        const controls = regions.map((region) => button(region, '会话勿扰'))
        for (const value of [true, false]) {
          const start = personal.length
          const untouched = preferenceWrites.length
          await Promise.all([
            page.waitForResponse((r) => r.request().method() === 'PUT' && r.url().endsWith('/appearance')),
            activate(controls[section], method),
          ])
          for (const region of regions)
            await region.getByRole('button', { name: '会话勿扰', pressed: value, exact: true }).waitFor()
          check(
            mute[section][method][Number(!value)],
            [
              await menu.isVisible(),
              await Promise.all(controls.map((c) => c.getAttribute('aria-pressed'))),
              personal.slice(start),
              preferenceWrites.length - untouched,
              commandWrites.length,
              lifecycleWrites.length,
            ],
            [true, [String(value), String(value)], [value ? [{ target, threadId }] : []], 0, 0, 0],
          )
        }
      }
    }
  } finally {
    page.off('request', log)
  }
}
