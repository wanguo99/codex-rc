import { check } from './check.mjs'

const btn = (p, name) => p.getByRole('button', { name, exact: true })
const paint = (p) =>
  p.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  )

export async function scan(p, complete, original) {
  const requests = []
  const record = (req) => requests.push(req.method())
  p.on('request', record)
  const states = []
  try {
    for (const issue of ['restart', null]) {
      await p.evaluate((value) => {
        window.issue.value = value
      }, issue)
      // The restored banner holds the same slot for a further 2.4 seconds.
      await p.locator('[data-state="' + (issue ?? 'restored') + '"].service-notice').waitFor()
      if (!issue) await p.locator('.service-notice').waitFor({ state: 'detached' })
      await paint(p)
      states.push([
        await complete.isVisible(),
        await original.evaluate((el) => el.isConnected && document.querySelector('.scan-complete') === el),
      ])
    }
  } finally {
    p.off('request', record)
  }
  check(
    'W22-211',
    [states, requests],
    [
      [
        [false, true],
        [true, true],
      ],
      [],
    ],
  )
}

export async function blank(p, drawer, swipe, gone) {
  const list = p.locator('.thread-list')
  const settle = () => gone(p.locator('.workspace[data-swipe]'))
  const actions = list.locator('.row-quick-actions')
  await list.locator('.row-more').first().tap()
  await actions.waitFor()
  await list.dispatchEvent('pointerdown', {
    pointerId: 81,
    isPrimary: true,
    pointerType: 'touch',
    button: 0,
    bubbles: true,
  })
  await gone(actions)
  const rejected = []
  for (const [start, dx, dy, ms] of [
    [23, 155, 0, 120],
    [24, 26, 0, 120],
    [24, 110, 160, 120],
    [24, 150, 0, 720],
  ]) {
    await swipe(list, start, dx, dy, 'touchend', ms)
    await settle()
    rejected.push(await drawer.count())
  }
  const threshold = Math.min(90, p.viewportSize().width * 0.22)
  await swipe(list, 24, Math.ceil(threshold), 0)
  await drawer.waitFor()
  check('W07-022', [rejected, await actions.count(), await drawer.isVisible()], [[0, 0, 0, 0], 0, true])
  await btn(drawer, '会话列表').click()
  await gone(drawer)
}

export async function account({ stored, updated, retain, blocked }, workbench) {
  check(
    'W07-070',
    [stored.account, stored.revision, updated, retain, blocked],
    [
      'account',
      1,
      {
        target: 'lab',
        epoch: 'current',
        threadId: 'alpha',
        account: 'second',
        revision: 2,
        fullscreen: true,
        archived: false,
      },
      true,
      null,
    ],
  )
  // Release the native account only after selecting the session. An entry
  // replaced by another history owner must never be rewritten by this read.
  for (const changed of [false, true]) {
    const gate = Promise.withResolvers()
    let requests = 0
    try {
      await workbench(
        async ({ page, open, preferences, lifecycleWrites }) => {
          await open()
          const read = () => page.evaluate(() => history.state?.codexRcOpenSession)
          const initial = await read()
          if (changed)
            await page.evaluate(() =>
              history.replaceState(
                {
                  ...history.state,
                  codexRcOpenSession: { ...history.state.codexRcOpenSession, threadId: 'other' },
                },
                '',
              ),
            )
          const received = page.waitForResponse(
            (response) => response.url().endsWith('/targets/east/preferences') && response.status() === 200,
          )
          gate.resolve()
          await received
          await paint(page)
          const latest = await read()
          check(
            'W07-070',
            [
              requests,
              initial?.account,
              initial?.target,
              initial?.threadId,
              latest?.account,
              latest?.threadId,
              lifecycleWrites.length,
            ],
            [
              1,
              null,
              'east',
              'shared',
              changed ? null : preferences.east.scope,
              changed ? 'other' : 'shared',
              0,
            ],
          )
        },
        {},
        ({ page }) =>
          page.route('**/targets/east/preferences', async (route) => {
            if (route.request().method() === 'GET') {
              requests++
              await gate.promise
            }
            await route.fallback()
          }),
      )
    } finally {
      gate.resolve()
    }
  }
}

export async function archived(workbench) {
  await workbench(
    async ({ page, statusFilter, open, lifecycleWrites, controls, commandWrites, input }) => {
      await statusFilter.selectOption('archived')
      await open('已归档样例')
      await page.waitForFunction(() => history.state?.codexRcOpenSession?.archived)
      const request = page.waitForRequest((r) => new URL(r.url()).searchParams.get('archived') === 'true')
      await page.reload()
      const req = await request
      await page.getByRole('heading', { name: '已归档样例', exact: true }).waitFor()
      await paint(page)
      const stored = await page.evaluate(() => history.state.codexRcOpenSession)
      check(
        'W07-076',
        [
          req.method(),
          await statusFilter.inputValue(),
          stored.archived,
          stored.threadId,
          stored.target,
          (await input.count()) > 0 && (await input.isEditable()),
          !!controls.liveSelection?.scope,
          lifecycleWrites.length,
          commandWrites.length,
        ],
        ['GET', 'archived', true, 'created-1', 'west', false, false, 0, 0],
      )
    },
    {},
    ({ created, row }) => {
      created.push({
        target: 'west',
        archived: true,
        thread: { ...row('created-1', '已归档样例'), attached: false, status: 'notLoaded' },
      })
    },
  )
}

export async function guide(p, panel, rail, close) {
  await paint(p)
  check(
    'W24-466',
    [
      await panel.isVisible(),
      await rail.getAttribute('aria-expanded'),
      await close.evaluate((el) => el === document.activeElement),
    ],
    [true, 'true', true],
  )
}

export async function terminal({ p, panel, binary, openFrames, closed }, covered) {
  await paint(p)
  check(
    'W24-716',
    [
      await panel.evaluate((el) => el.inert),
      await p.locator('.update-float').isVisible(),
      binary.length,
      openFrames().length,
      closed.length,
    ],
    [covered, covered, 0, 1, 0],
  )
}
