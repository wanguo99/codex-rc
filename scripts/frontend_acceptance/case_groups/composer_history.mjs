import { check } from './check.mjs'

export function source(results) {
  check(
    'W15-057',
    [results.filtered, results.limited.length],
    [['确认的本地文本', '新', '保留内联 [image] 标记', '重复', '旧'], 10],
  )
}
export async function keyboard(input, cursors, chat, at, writes) {
  check(
    'W15-081',
    [
      cursors,
      await input.inputValue(),
      await chat.getByText('第一段合成内容').count(),
      Math.abs((await chat.evaluate((el) => el.scrollTop)) - at) < 2,
      writes,
    ],
    [['older-messages', 'second'], '第一段合成内容', 0, true, []],
  )
}
export async function touch(page, input, prev) {
  check(
    'W15-082',
    [
      await input.inputValue(),
      await prev.isDisabled(),
      await page.evaluate(() => window.reads.map((r) => r.signal.aborted)),
    ],
    ['一', true, [false]],
  )
}
export async function failure(page, input, prev) {
  check(
    'W15-086',
    [
      await page.getByText('历史输入读取失败，可再次尝试').isVisible(),
      await input.inputValue(),
      await prev.isEnabled(),
      await page.evaluate(() => window.reads.length),
    ],
    [true, '一', true, 1],
  )
}
export async function retry(page, input, prev) {
  check(
    'W15-087',
    [
      await page.getByText('历史输入读取失败，可再次尝试').count(),
      await input.inputValue(),
      await prev.isDisabled(),
      await page.evaluate(() => window.reads.length),
    ],
    [0, '一', true, 2],
  )
}
export async function cancel(page, reason, input) {
  const id = { edit: 'W15-091', external: 'W15-092', disabled: 'W15-093', unmount: 'W15-094' }[reason]
  if (!id) return
  const expected = { edit: '编辑中', external: '外部替换', disabled: '起点', unmount: null }[reason]
  const state = await page.evaluate(() => [window.reads.at(-1).signal.aborted, window.props.modelValue])
  check(
    id,
    [
      state,
      (await input.count()) ? await input.inputValue() : null,
      await page.getByText('过期输入').count(),
    ],
    [[true, expected ?? '起点'], expected, 0],
  )
}
export async function accounts(page, result) {
  const probe = await page.evaluate(async () => {
    const { useSessionDrafts } = await import('/src/features/composer/index.ts')
    const { useEnvironmentRuntime } = await import('/src/application/runtime/useEnvironmentRuntime.ts')
    let owner = null,
      revision = 2
    const scope = Vue.effectScope()
    const drafts = scope.run(() => useSessionDrafts(() => owner))
    const target = { target: 'sample', epoch: 'epoch', threadId: 'thread' }
    const peer = { ...target, target: 'peer' }
    const values = () => [drafts.draft(target), drafts.draft(peer)]
    const discarded = []
    const runtime = scope.run(() =>
      useEnvironmentRuntime(
        {
          identity: { principalId: 'synthetic', workspaceId: 'isolated', deviceId: 'fixture' },
          revalidateRecovery: async () => true,
          adapter: {
            listEnvironments: async () => [
              { target: 'sample', manageable: true, configRevision: revision, connection: 'online' },
              { target: 'peer', manageable: true, configRevision: 2, connection: 'online' },
            ],
          },
        },
        (key) => {
          discarded.push(key)
          drafts.forgetTarget(key)
        },
      ),
    )
    async function read() {
      const { manageable } = await runtime.refresh(new AbortController().signal, () => true)
      drafts.prune({}, manageable)
      return values()
    }
    try {
      drafts.updateDraft('sample', 'epoch', 'thread', '保留')
      drafts.updateDraft('peer', 'epoch', 'thread', '另一份')
      owner = 'owner'
      drafts.observeAccount(target, owner)
      const bound = values()
      owner = 'changed'
      const hidden = values()
      owner = 'owner'
      const first = await read()
      revision++
      const last = await read()
      return { bound, hidden, first, last, discarded }
    } finally {
      scope.stop()
    }
  })
  check(
    'W15-097',
    [probe.bound, probe.hidden],
    [
      ['保留', '另一份'],
      ['', '另一份'],
    ],
  )
  check('W15-101', [result[0], probe.first], ['草稿', ['保留', '另一份']])
  check('W15-109', [probe.discarded, probe.last], [['sample'], ['', '另一份']])
}

export async function mismatch(page) {
  // The archived deletion branch left a peer in each of two synthetic
  // targets. A mismatched control reply must clear only the affected target.
  const result = await page.evaluate(async () => {
    const w = window.mountedApp._instance.subTree.component.setupState
    const scope = { target: 'sample', epoch: 'next', threadId: 'sibling' }
    const peer = { target: 'other', epoch: 'next', threadId: 'deleted' }
    const values = () => [w.drafts.draft(scope), w.drafts.draft(peer)]
    w.reader.selected.value = scope
    await Vue.nextTick()
    await Vue.nextTick()
    const before = values()
    w.commands.checking.value = false
    w.commands.control.value = {
      targetRevision: 9,
      permitted: false,
      thread: { id: scope.threadId, attached: false },
    }
    await Vue.nextTick()
    const after = values()
    w.reader.selected.value = null
    await Vue.nextTick()
    return [before, after]
  })
  check('W15-110', result, [
    ['同目标', '异目标'],
    ['', '异目标'],
  ])
}
export async function rejected(page, input, restore) {
  check(
    'W15-106',
    [await page.getByText(/合成复查失败/).isVisible(), await input.inputValue(), await restore.isEnabled()],
    [true, '', true],
  )
}
export async function replaced(input, restore) {
  check('W15-107', [await input.inputValue(), await restore.count()], ['本次编辑', 0])
}
export async function cleared(page, input, title, writes) {
  check(
    'W15-114',
    [
      await page.getByText(title + ' 最近消息', { exact: true }).isVisible(),
      await input.inputValue(),
      await page.getByRole('button', { name: '恢复上次草稿', exact: true }).count(),
      writes,
    ],
    [true, '', 0, []],
  )
}
export async function draftJourneys(workbench) {
  // Hold the synthetic replacement socket's first snapshot until the old
  // connection has retired. Keep these operations out of the asset-reload test.
  let held = false
  await workbench(
    async ({ page, open, controls, input, versions, publish, commandWrites, lifecycleWrites }) => {
      await open()
      await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
      await input.fill('同代次')
      const old = controls.eventSocket
      const epoch = versions.east.epoch
      // Force a pending history read. A clean transcript can otherwise be
      // restored from memory without any network activity after an update.
      await page.evaluate(() => {
        const fetch = window.fetch
        window.fetch = (url, options) => {
          if (!String(url).includes('/threads/shared/transcript?')) return fetch(url, options)
          window.fetch = fetch
          window.oldRead = options.signal
          return new Promise((resolve) => {
            window.settle = () =>
              resolve(Response.json({ targetId: 'east', threadId: 'shared', epoch: 'east-epoch', turns: [] }))
          })
        }
      })
      await page.getByRole('button', { name: '加载更早消息', exact: true }).click()
      await page.waitForFunction(() => !!window.oldRead)
      held = true
      const targets = page.waitForResponse('**/targets')
      old.send(JSON.stringify({ type: 'service.updating', schemaVersion: 2 }))
      await page.getByText('服务更新中，正在自动重连…', { exact: true }).waitFor()
      await targets
      await page.evaluate(() => window.settle())
      const deadline = Date.now() + 7000
      while (controls.eventSocket === old && Date.now() < deadline) await page.waitForTimeout(50)
      const reread = page.waitForResponse('**/threads/shared/transcript*')
      held = false
      publish()
      await reread
      check(
        'W15-120',
        [
          await page.evaluate(() => window.oldRead.aborted),
          old !== controls.eventSocket,
          versions.east.epoch === epoch,
          await input.inputValue(),
          commandWrites,
          lifecycleWrites,
        ],
        [true, true, true, '同代次', [], []],
      )
    },
    { holdVersions: () => held },
  )
  const { onNextMessagePreflight } = await import('../../run/frontend/tests/workspace/message-preflight.mjs')
  await workbench(async ({ page, open, input, controls, a, commandWrites }) => {
    await open()
    await page.locator('.attach-button:enabled').waitFor()
    const [choose] = await Promise.all([
      page.waitForEvent('filechooser'),
      page.locator('.attach-button').click(),
    ])
    const image = await page.evaluate(
      () => document.createElement('canvas').toDataURL('image/png').split(',')[1],
    )
    await choose.setFiles([
      { name: 'fixture.txt', mimeType: 'text/plain', buffer: Buffer.from('fixture') },
      { name: 'fixture.png', mimeType: 'image/png', buffer: Buffer.from(image, 'base64') },
    ])
    const file = page.locator('.composer .attached-file'),
      thumb = page.locator('.composer .attachment-thumb')
    await file.waitFor()
    await thumb.waitFor()
    await input.fill('未提交原稿')
    let checks = 0
    await onNextMessagePreflight(page, async (route) => {
      checks++
      a.status = 'active'
      a.activeTurnId = 'new-active'
      controls.controlStatusOverride = { inputVersion: 'c'.repeat(64) }
      await route.fallback()
    })
    await page.locator('button.send:enabled').click()
    await page.getByText(/该会话已有新输入/).waitFor()
    await page.locator('.composer-stop:enabled').waitFor()
    check(
      'W15-099',
      [
        checks,
        await input.inputValue(),
        await file.count(),
        await thumb.count(),
        await page.locator('.message.user').filter({ hasText: '未提交原稿' }).count(),
        commandWrites,
      ],
      [1, '未提交原稿', 1, 1, 0, []],
    )
  })
}
export async function defer(input, writes) {
  check(
    'W15-117',
    [await input.inputValue(), await input.evaluate((el) => el !== document.activeElement), writes],
    ['不自动重载', true, []],
  )
}
export async function paired(input) {
  const result = await input.evaluate((el) => {
    el.value = 'x😀'
    el.setSelectionRange(3, 3)
    const edit = (inputType, start, end, replacement) => {
      const options = { inputType, bubbles: true, data: replacement || null }
      el.dispatchEvent(new InputEvent('beforeinput', options))
      el.setRangeText(replacement, start, end, 'end')
      el.dispatchEvent(new InputEvent('input', options))
      return [el.value, el.selectionStart]
    }
    return [edit('deleteContentBackward', 1, 3, ''), edit('insertLineBreak', 1, 1, '\n')]
  })
  check('W15-031', result, [
    ['x', 1],
    ['x😀\n', 4],
  ])
}
export async function denied(input, page) {
  check(
    'W15-046',
    [
      await page.getByText(/长按粘贴，或使用 Ctrl\+V \/ ⌘V/).isVisible(),
      await input.evaluate((el) => [el.value, el === document.activeElement]),
    ],
    [true, ['ab😀😀', true]],
  )
}
export async function cursor(input, page) {
  const cases = [
    ['W15-062', false, 'ArrowUp'],
    ['W15-063', false, 'ArrowDown'],
    ['W15-064', true, 'ArrowUp'],
    ['W15-065', true, 'ArrowDown'],
  ]
  await page.setViewportSize({ width: 360, height: 760 })
  for (const [id, wrapped, key] of cases) {
    const text = wrapped ? '视觉折行'.repeat(30) : '第一行\n第二行\n第三行'
    await input.fill(text)
    await page.waitForFunction(() => {
      const input = document.querySelector('.composer-editor textarea')
      return input.clientHeight > 2 * parseFloat(getComputedStyle(input).lineHeight)
    })
    const before = key === 'ArrowUp' ? text.length : 0
    await input.evaluate((el, index) => el.setSelectionRange(index, index), before)
    await input.press(key)
    const [value, start, end] = await input.evaluate((el) => [el.value, el.selectionStart, el.selectionEnd])
    check(
      id,
      [
        value === text,
        key === 'ArrowUp' ? start < before : start > before,
        start === end,
        await page.getByText(/历史 1\//).count(),
      ],
      [true, true, true, 0],
    )
  }
}
