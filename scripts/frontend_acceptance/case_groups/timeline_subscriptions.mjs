import { check } from './check.mjs'

const button = (loc, name) => loc.getByRole('button', { name, exact: true })
const focused = (loc) => loc.evaluate((el) => el === document.activeElement)
const live = (chat) => chat.getByRole('switch', { name: '实时执行记录' })
const rowState = (rows) => rows.evaluateAll((els) => els.map((el) => el.getAttribute('aria-expanded')))
export async function west(east, west, sw, controls, chat) {
  const scope = 'W14-013',
    off = 'W14-011'
  check(
    scope,
    [west > east, controls.liveSelection.scope, await chat.getByText('先前东侧输出').count()],
    [true, { target: 'west', epoch: 'west-epoch', threadId: 'shared' }, 0],
  )
  check(off, [!!controls.liveSelection.activity, await sw.getAttribute('aria-checked')], [false, 'false'])
}
export async function east(west, sw, controls, chat) {
  const restore = 'W14-011',
    scope = 'W14-013'
  check(
    restore,
    [
      controls.liveSelection.subscription > west,
      controls.liveSelection.activity,
      await sw.getAttribute('aria-checked'),
    ],
    [true, true, 'true'],
  )
  check(
    scope,
    [
      controls.liveSelection.scope,
      await chat.getByText('新东侧输出').isVisible(),
      await chat.getByText(/过期帧|先前东侧输出|关闭前旧帧/).count(),
    ],
    [{ target: 'east', epoch: 'east-epoch', threadId: 'shared' }, true, 0],
  )
}
export async function wire(p, results) {
  const id = 'W14-019'
  check(id, results.slice(0, 9), [true, false, true, false, false, false, true, false, false])
  const more = await p.evaluate(async () => {
    const { parseLiveTranscript } = await import('/src/adapters/events/frames.ts')
    const scope = { target: 'east', threadId: 't', epoch: 'e' }
    const base = {
      type: 'transcript.live',
      schemaVersion: 2,
      targetId: 'east',
      threadId: 't',
      epoch: 'e',
      subscription: 1,
      reset: true,
      turns: [{ id: 'u', status: 'inProgress', items: [] }],
    }
    const item = { id: 'tool', text: 'cmd', type: 'commandExecution' }
    return [
      { exitCode: 0 },
      { exitCode: 0.25 },
      { durationMs: 2500 },
      { durationMs: Number.MAX_SAFE_INTEGER + 1 },
      { type: 'agentMessage' },
      { text: 'a'.repeat(6001) },
      { output: 'a'.repeat(6000) },
    ].map(
      (change) =>
        !!parseLiveTranscript(
          { ...base, activity: { turnId: 'u', items: [{ ...item, ...change }] } },
          1,
          scope,
        ),
    )
  })
  check(id, more, [true, false, true, false, false, false, true])
}
export async function closed(toggle, chat) {
  const id = 'W14-021'
  check(id, [await rowState(toggle), await chat.locator('.turn-activity').count()], [['false', 'false'], 0])
}
export async function opened(toggle, chat) {
  const id = 'W14-021'
  check(
    id,
    [await rowState(toggle), await chat.locator('.tool-item').count(), await focused(toggle.first())],
    [['true', 'false'], 1, true],
  )
}
export async function exclusive(toggle, chat) {
  const id = 'W14-030'
  check(
    id,
    [await rowState(toggle), await chat.locator('.turn-activity').count(), await focused(toggle.nth(1))],
    [['false', 'true'], 1, true],
  )
}
export async function collapsed(toggle, chat) {
  const id = 'W14-028'
  check(
    id,
    [await rowState(toggle), await chat.locator('.turn-activity').count(), await focused(toggle.nth(1))],
    [['false', 'false'], 0, true],
  )
}
export async function space(toggle, chat) {
  const open = 'W14-024',
    close = 'W14-025'
  check(
    open,
    [
      await focused(toggle.first()),
      await rowState(toggle),
      await chat.getByText('命令cmd', { exact: true }).count(),
    ],
    [true, ['true', 'false'], 1],
  )
  await toggle.first().click()
  check(
    close,
    [await focused(toggle.first()), await rowState(toggle), await chat.locator('.turn-activity').count()],
    [true, ['false', 'false'], 0],
  )
}
export async function empty(chat) {
  const id = 'W14-040'
  const no = chat.getByText('本轮暂无可用执行记录。', { exact: true })
  await no.waitFor()
  check(
    id,
    [
      await no.isVisible(),
      await chat.locator('.tool-item').count(),
      await button(chat, '加载更早执行记录').count(),
    ],
    [true, 0, 0],
  )
}
export async function none(controls, chat, workbench, sendLiveFrame) {
  const unsub = 'W14-012',
    mouse = 'W14-003',
    space = 'W14-005',
    close = 'W14-007',
    switches = 'W14-014'
  check(
    unsub,
    [
      controls.liveSelection.scope,
      !!controls.liveSelection.activity,
      await chat.locator('.turn-activity').isVisible(),
    ],
    [null, false, false],
  )
  await workbench(
    async ({ page: p, controls: bus, open, chat: pane, statusFilter, commandWrites, lifecycleWrites }) => {
      const history = []
      await p.route('**/turns/*/activity?*', (r) => {
        const url = new URL(r.request().url())
        history.push([url.pathname.split('/').at(-2), url.searchParams.get('archived')])
        return r.fulfill({
          json: {
            items: [{ id: 'entry', type: 'commandExecution', text: '面板记录', status: 'completed' }],
            nextCursor: null,
          },
        })
      })
      await open()
      await bus.waitForLiveSelection('east', 'shared')
      const sw = live(pane),
        latest = pane.locator('.activity-body-inline')
      let seq = bus.liveSelection.subscription
      const update = async (active, key) => {
        if (active) await latest.getByText('面板记录', { exact: true }).waitFor()
        else await latest.waitFor({ state: 'detached' })
        for (let i = 0; i < 60 && bus.liveSelection.subscription === seq; i++) await p.waitForTimeout(25)
        const request = bus.liveSelection
        const id = active ? (key ? space : mouse) : close
        check(
          id,
          [
            await sw.getAttribute('aria-checked'),
            !!request.activity,
            request.subscription > seq,
            await latest.count(),
          ],
          [String(active), active, true, Number(active)],
        )
        check(
          switches,
          [request.scope.target, request.scope.threadId, 'activity' in request, request.activity ?? null],
          ['east', 'shared', active, active ? true : null],
        )
        seq = request.subscription
      }
      await sw.click()
      await update(true, false)
      await sw.click()
      await update(false, false)
      await sw.press('Space')
      await update(true, true)
      check(space, history, [
        ['current', 'false'],
        ['current', 'false'],
      ])
      const indicator = p.locator('.working')
      await indicator.getByText(/Codex 正在处理/).waitFor()
      const running = 'W14-141',
        retry = 'W14-145',
        unknown = 'W14-146',
        done = 'W14-147'
      check(
        running,
        [
          await indicator.locator('.processing-dot').isVisible(),
          await indicator.locator('.retrying').count(),
        ],
        [true, 0],
      )
      for (const [attempt, id, text] of [
        ['1/5', retry, 'Reconnecting… 1/5'],
        ['2/5', retry, 'Reconnecting… 2/5'],
        ['', unknown, 'Reconnecting…'],
        [null, done, 'Codex 正在处理'],
      ]) {
        sendLiveFrame(bus, attempt === '1/5', [
          { id: 'current', status: 'inProgress', retryProgress: attempt, items: [] },
        ])
        await indicator.getByText(text, { exact: attempt !== null }).waitFor()
        check(
          id,
          [
            (await indicator.innerText()).includes(text),
            await indicator.locator('.retrying').count(),
            commandWrites.length,
          ],
          [true, Number(attempt !== null), 0],
        )
      }
      const archived = 'W14-029',
        reset = 'W14-033'
      await statusFilter.selectOption('archived')
      await bus.waitForLiveSelection(undefined, undefined)
      await open('归档执行样例')
      await button(pane, '执行记录').click()
      await pane.getByText('面板记录', { exact: true }).waitFor()
      check(
        archived,
        [
          history.at(-1),
          bus.liveSelection.scope,
          await live(pane).count(),
          commandWrites.length,
          lifecycleWrites.length,
        ],
        [['past', 'true'], null, 0, 0, 0],
      )
      await statusFilter.selectOption('all')
      await open()
      await bus.waitForLiveSelection('east', 'shared')
      check(
        reset,
        [
          await pane.locator('.turn-activity:not(.activity-body-inline)').count(),
          await pane.locator('button[aria-expanded=true]').count(),
          history.filter(([name]) => name === 'past').length,
        ],
        [0, 0, 1],
      )
    },
    {},
    async ({ a, created, row, page }) => {
      Object.assign(a, { status: 'active', activeTurnId: 'current' })
      created.push({
        target: 'west',
        archived: true,
        thread: { ...row('created-1', '归档执行样例'), attached: false, status: 'notLoaded' },
      })
      await page.route('**/threads/created-1/transcript*', (r) =>
        r.fulfill({
          json: {
            targetId: 'west',
            epoch: 'west-epoch',
            threadId: 'created-1',
            turns: [
              {
                id: 'past',
                status: 'completed',
                hasActivity: true,
                items: [{ id: 'old', type: 'agentMessage', text: '归档正文' }],
              },
            ],
            nextCursor: null,
          },
        }),
      )
    },
  )
}
export async function tap(p, command, input, historical) {
  const id = historical ? 'W14-169' : 'W14-171'
  check(
    id,
    [await command.isVisible(), await input.isVisible(), await p.locator('.workspace.chat-reading').count()],
    [true, !historical, Number(historical)],
  )
}
export async function modal(p, detail, input, historical) {
  const id = historical ? 'W14-172' : 'W14-173'
  check(
    id,
    [
      await detail.evaluate((el) => el.matches(':modal')),
      await input.isVisible(),
      await p.locator('.workspace.chat-reading').count(),
    ],
    [true, !historical, Number(historical)],
  )
}
export async function finished(input, historical, writes) {
  const id = historical ? 'W14-172' : 'W14-173'
  check(id, [await input.isVisible(), writes.length], [!historical, 0])
}
export async function keep(p, items) {
  const id = 'W14-174'
  check(
    id,
    [await p.evaluate(() => window.loads), await items.locator('pre').allTextContents()],
    [1, ['执行页', '实时甲']],
  )
}
export async function clear(p, items) {
  const unset = 'W14-017',
    retained = 'W14-175'
  check(unset, [await p.getByText('实时甲').count(), await p.getByText('实时乙').count()], [0, 0])
  check(
    retained,
    [await items.locator('pre').allTextContents(), await p.evaluate(() => window.loads)],
    [['执行页'], 1],
  )
}
