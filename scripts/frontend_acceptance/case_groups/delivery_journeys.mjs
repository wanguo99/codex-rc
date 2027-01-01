import { check } from './check.mjs'
import { onNextMessagePreflight } from '../../run/frontend/tests/workspace/message-preflight.mjs'

const messages = '**/targets/east/threads/shared/messages'
const send = (page) => page.locator('button.send:enabled')
const active = (page) => page.locator('.composer-stop:enabled')
const marker = (page) => page.getByRole('button', { name: '发送失败', exact: true })
async function attach(input) {
  return input.evaluate((el) => {
    const c = document.createElement('canvas')
    c.width = c.height = 8
    const url = c.toDataURL('image/png')
    const bytes = Uint8Array.from(atob(url.split(',')[1]), (x) => x.charCodeAt(0))
    const data = new DataTransfer()
    data.items.add(new File([bytes], 'fixture.png', { type: 'image/png' }))
    const paste = new ClipboardEvent('paste', { bubbles: true, cancelable: true })
    Object.defineProperty(paste, 'clipboardData', { value: data })
    el.dispatchEvent(paste)
    return url
  })
}

export async function outcomes(workbench) {
  await workbench(
    async ({ page, input, open, commandWrites }) => {
      const failureMessage = '合成错误'
      await page.route('**/threads/shared/transcript*', (route) =>
        route.fulfill({
          json: {
            targetId: 'east',
            epoch: 'east-epoch',
            threadId: 'shared',
            nextCursor: null,
            turns: [
              {
                id: 'previous-turn',
                status: 'failed',
                failureMessage,
                items: [{ type: 'userMessage', id: 'old', text: '原输入' }],
              },
            ],
          },
        }),
      )
      await open()
      const error = await page.locator('.turn-failure').innerText()
      await input.fill('手动继续')
      const before = commandWrites.length
      await Promise.all([page.waitForResponse(messages), send(page).click()])
      check(
        'W17-040',
        [error, before, commandWrites.map(({ body }) => [body.text, body.expectedTurnId])],
        [failureMessage, 0, [['手动继续', null]]],
      )
    },
    {},
    ({ controls }) => {
      controls.controlStatusOverride = { status: 'systemError', quotaRecovery: null }
    },
  )

  for (const [id, enter] of [
    ['W17-041', false],
    ['W17-042', true],
  ]) {
    await workbench(async ({ page, open, input, commandWrites }) => {
      await open()
      await page.locator('.attach-button:enabled').waitFor()
      await attach(input)
      await send(page).waitFor()
      await page.locator('.attachment-preview').getByRole('button', { name: '移除', exact: true }).click()
      const disabled = await page.locator('button.send').isDisabled()
      if (!enter) await input.fill('  ')
      const image = await attach(input)
      await send(page).waitFor()
      await Promise.all([page.waitForResponse(messages), enter ? input.press('Enter') : send(page).click()])
      await page.locator('button.send[aria-busy=false]').waitFor()
      const { body } = commandWrites[0]
      check(
        id,
        [
          disabled,
          commandWrites.length,
          body.text,
          body.images.length,
          body.images[0] === image,
          await page.locator('.composer .attachment-thumb').count(),
        ],
        [true, 1, '', 1, true, 0],
      )
    })
  }
}

export async function identity(workbench) {
  for (const [id, account] of [
    ['W17-120', true],
    ['W17-121', false],
  ]) {
    await workbench(
      async ({
        page,
        controls,
        open,
        input,
        commandWrites,
        preferences,
        targets,
        versions,
        a,
        publish,
        sessionRow,
      }) => {
        const target = targets.find((t) => t.id === 'east')
        const bound = () =>
          page.waitForFunction(
            ({ account, revision }) => {
              const view = history.state?.codexRcOpenSession
              return view?.target === 'east' && view.account === account && view.revision === revision
            },
            { account: preferences.east.scope, revision: target.configRevision },
          )
        await open()
        await bound()
        controls.rejectNext = true
        await input.fill('旧预览')
        await send(page).click()
        await marker(page).waitFor()
        await input.fill('旧草稿')
        await open('项目 B')
        await page.getByText('项目 B 最近消息', { exact: true }).waitFor()
        if (account) {
          const changed = page.waitForResponse(
            (res) => res.url().endsWith('/targets/east/preferences') && res.request().method() === 'GET',
          )
          preferences.east.scope = 'd'.repeat(64)
          versions.east.preferencesRevision = 1
          publish()
          await (await changed).finished()
        } else {
          target.configRevision++
          versions.east.revision++
          a.title = '变更后的项目'
          publish()
          await sessionRow(a.title).waitFor()
        }
        await page.evaluate(() => {
          window.reappeared = false
          new MutationObserver(() => {
            if (document.querySelector('.transcript')?.textContent.includes('旧预览'))
              window.reappeared = true
          }).observe(document.body, { childList: true, subtree: true, characterData: true })
        })
        await open(a.title)
        await bound()
        await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
        await page.locator('.attach-button:enabled').waitFor()
        check(
          id,
          [
            await page.evaluate(() => window.reappeared),
            await marker(page).count(),
            await input.inputValue(),
            commandWrites.length,
          ],
          [false, 0, '', 1],
        )
      },
    )
  }
}

export async function bounds(workbench) {
  for (const [id, width] of [
    ['W17-135', 1200],
    ['W17-136', 320],
  ]) {
    await workbench(
      async ({ page, open, input, chat, controls, commandWrites }) => {
        await open()
        await page.getByText('项目 A 最近消息', { exact: true }).waitFor()
        await page.emulateMedia({ reducedMotion: 'reduce' })
        controls.rejectNext = true
        await input.fill('长消息测试'.repeat(640))
        const gate = Promise.withResolvers()
        await page.route(
          messages,
          async (route) => {
            await gate.promise
            await route.fallback()
          },
          { times: 1 },
        )
        try {
          await Promise.all([page.waitForRequest(messages), send(page).click()])
          await page.locator('.message-delivery[data-state=submitting]').waitFor()
          await page.waitForFunction(() => {
            const el = document.querySelector('.chat .transcript')
            return (
              el.scrollHeight > el.clientHeight + 60 && el.scrollHeight - el.scrollTop - el.clientHeight <= 2
            )
          })
          const bottom = await chat.evaluate(
            (el) =>
              el.scrollHeight > el.clientHeight && el.scrollHeight - el.scrollTop - el.clientHeight <= 2,
          )
          check('W17-081', [bottom, commandWrites.length, await input.inputValue()], [true, 0, ''])
        } finally {
          gate.resolve()
        }
        await marker(page).waitFor()
        const samples = await chat.evaluate(async (el) => {
          const button = el.querySelector('.message-delivery')
          const bounds = el.getBoundingClientRect()
          const positions = []
          for (const y of [el.scrollHeight, el.scrollHeight / 2]) {
            el.scrollTop = y
            await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
            const rect = button.getBoundingClientRect(),
              body = button.nextElementSibling.getBoundingClientRect()
            positions.push([
              rect.left >= bounds.left,
              rect.right < body.left,
              rect.top >= bounds.top,
              rect.bottom <= bounds.bottom,
              body.right <= bounds.right,
              el.scrollWidth <= el.clientWidth + 1,
              getComputedStyle(button).position === 'sticky',
              rect.width < button.querySelector('button').getBoundingClientRect().width,
            ])
          }
          return positions
        })
        check(id, [samples, commandWrites.length], [Array(2).fill(Array(8).fill(true)), 1])
      },
      { viewport: { width, height: 610 }, hasTouch: width < 500 },
    )
  }
}

export async function preflight(workbench) {
  const ver = (v) => v?.repeat(64) ?? null
  const peer = '44444444-4444-4444-9444-444444444444'
  await workbench(
    async ({ page, input, open, controls, a, commandWrites }) => {
      await open()
      await input.fill('后到的消息')
      await send(page).waitFor()
      check('W17-055', [await send(page).isEnabled(), commandWrites.length], [true, 0])
      await onNextMessagePreflight(page, async (route) => {
        Object.assign(a, { status: 'active', activeTurnId: 'peer-task' })
        controls.controlStatusOverride = { inputVersion: ver('b'), serialMessages: true }
        await route.fallback()
      })
      await Promise.all([page.waitForResponse(messages), send(page).click()])
      const { action, body } = commandWrites[0]
      check(
        'W17-060',
        [commandWrites.length, body.text, body.expectedTurnId, body.inputVersion],
        [1, '后到的消息', 'peer-task', ver('b')],
      )
      // Browser opt-in only. delivery_serial.py checks capacity, timeout and predecessor.
      check(
        'W17-062',
        [action, body.followCurrent, !!body.operationId && body.operationId !== peer],
        ['message', true, true],
      )
    },
    {},
    ({ commandRecords, controls }) => {
      controls.controlStatusOverride = { inputVersion: ver('a'), serialMessages: true }
      commandRecords.push({
        targetId: 'east',
        threadId: 'shared',
        operationId: peer,
        action: 'message',
        state: 'submitting',
        reviewed: false,
      })
    },
  )

  for (const [id, turn, version] of [
    ['W17-064', null, 'b'],
    ['W17-066', 'original', 'b'],
    ['W17-067', 'original', null],
  ]) {
    await workbench(
      async ({ page, open, input, a, controls, commandWrites }) => {
        await open()
        await active(page).waitFor()
        await input.fill('保持原轮次')
        await onNextMessagePreflight(page, async (route) => {
          if (!version)
            return route.fulfill({
              json: {
                targetId: 'east',
                epoch: 'east-epoch',
                thread: a,
                inputVersion: null,
                attachmentPending: false,
              },
            })
          Object.assign(a, { status: turn ? 'active' : 'idle', activeTurnId: turn })
          controls.controlStatusOverride = { inputVersion: ver(version), serialMessages: false }
          await route.fallback()
        })
        await input.press('Enter')
        await page.getByText(version ? /该会话已有新输入/ : /无法核对输入版本/).waitFor()
        await send(page).waitFor()
        check(
          id,
          [
            commandWrites.length,
            await input.inputValue(),
            await page.locator('.message.user').filter({ hasText: '保持原轮次' }).count(),
            await active(page).count(),
          ],
          [0, '保持原轮次', 0, turn ? 1 : 0],
        )
      },
      {},
      ({ a, controls }) => {
        Object.assign(a, { status: 'active', activeTurnId: 'original' })
        controls.controlStatusOverride = { inputVersion: ver('a'), serialMessages: false }
      },
    )
  }
  await workbench(async ({ page, open, input, commandWrites, a }) => {
    await open()
    await input.fill('旧内容')
    const gate = Promise.withResolvers()
    await onNextMessagePreflight(page, async (route) => {
      await gate.promise
      Object.assign(a, { status: 'active', activeTurnId: 'replacement' })
      await route.fallback()
    })
    try {
      await Promise.all([page.locator('button.send[aria-busy=true]').waitFor(), send(page).click()])
      await input.fill('新草稿')
    } finally {
      gate.resolve()
    }
    await marker(page).waitFor()
    const old = page.locator('.message.user').filter({ hasText: '旧内容' })
    check(
      'W17-069',
      [
        await old.getByRole('status', { name: '发送失败' }).count(),
        await input.inputValue(),
        commandWrites.length,
      ],
      [1, '新草稿', 0],
    )
  })
}

export async function requestKind(page) {
  const result = await page.evaluate(async () => {
    const { useDelivery } = await import('/src/features/operations/index.ts')
    const { planRequestKind } = await import('/src/domain/planRequest.ts')
    const scope = { target: 'east', threadId: 'shared', epoch: 'east-epoch' }
    const responses = []
    for (const [mode, version] of [
      ['plan', 'a'],
      ['default', 'b'],
      ['default', 'a'],
    ]) {
      const effects = Vue.effectScope()
      effects.run(() => {
        const item = {
          id: 'preview',
          state: 'rejected',
          textOnly: true,
          scope,
          planUpdate: 'steps',
          message: { text: '旧请求', expectedTurnId: null, inputVersion: 'a' },
        }
        const error = Vue.ref(null),
          draft = Vue.ref('未发送')
        const writes = []
        const control = Vue.ref({
          thread: { status: 'idle', activeTurnId: null, collaborationMode: mode, modeRevision: 1, flags: [] },
          inputVersion: version,
        })
        const host = useDelivery(
          { draft, images: Vue.ref([]), inputScope: Vue.ref(scope) },
          {},
          { attachmentReading: Vue.ref(false) },
          {
            control,
            canSend: Vue.ref(true),
            error,
            sendingMessage: Vue.ref(false),
            submit: (msg) => writes.push(msg.text),
          },
          { starting: Vue.ref(false), requestKind: () => planRequestKind(control.value) },
          { visibleOutgoing: Vue.ref([item]), attempt: () => item },
          () => {},
          () => true,
        )
        host.deliveryAction(item.id, document.body)
        host.retryMessage()
        responses.push([writes, error.value, draft.value, host.retryPrompt.value])
      })
      effects.stop()
    }
    return responses
  })
  const blocked = [[], '会话已变化，请从工作计划重新发起。', '未发送', null]
  check('W17-224', result, [blocked, blocked, [['旧请求'], null, '未发送', null]])
}
