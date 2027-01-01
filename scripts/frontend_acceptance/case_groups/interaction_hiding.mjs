import { check } from './check.mjs'

const button = (root, name) => root.getByRole('button', { name, exact: true })
const input = (root) => root.getByPlaceholder('输入其他操作或答案')
const methods = ['click', 'Enter', 'Space']
const activate = (el, how) => (how === 'click' ? el.click() : how === 'tap' ? el.tap() : el.press(how))
const closeAsync = '关闭异步提问'
const localAsync = '收起异步提问'
const local = '关闭待处理交互'

export async function blocked(p, mode, ignored) {
  const ids = {
    dock: ['W18-440', 'W18-441', 'W18-442'],
    expanded: ['W18-457', 'W18-458', 'W18-459'],
    inline: ['W18-474', 'W18-475', 'W18-476'],
  }[mode]
  const unsent = await p.evaluate(() => window.sends)
  check(ids[0], [ignored[1], unsent], [true, []])
  check(ids[1], [ignored[0], unsent], [true, []])
  check(ids[2], [await button(p, closeAsync).isEnabled(), unsent], [true, []])
}

const scope = '**/targets/east/threads/shared/interactions/'
function issue(ctx, kind, key) {
  const isAsync = kind === 'async' || kind === 'dismiss'
  const make = (suffix) => ({
    id: suffix,
    header: '题目',
    question: key + ' ' + suffix,
    isOther: true,
    options: [],
  })
  const first = make('甲'),
    second = make('乙')
  const request = {
    key,
    title: '提问',
    submitted: false,
    method: isAsync ? 'agentMessage/asyncQuestion' : 'item/tool/requestUserInput',
    blocking: !isAsync,
    options: [],
    contextVersion: 'a'.repeat(64),
    questions: kind === 'batch' ? [first, second] : [first],
    ...(isAsync ? { dismissVersion: 'b'.repeat(64) } : {}),
  }
  const pending =
    kind === 'async' ? [request, { ...request, key: key + '-other', questions: [second] }] : [request]
  ctx.controls.windowFixtures = { east: pending, west: [] }
  Object.assign(ctx.a, {
    needsAttention: true,
    blockingAttention: !isAsync,
    pendingCount: pending.length,
    pendingKeys: pending.map((q) => q.key),
  })
  ctx.versions.east.revision++
  ctx.publish()
  return { request, first: first.question, second: second.question }
}

export async function exercise(workbench, mode) {
  const ids = {
    dock: [
      'W18-427',
      'W18-428',
      'W18-429',
      'W18-430',
      'W18-431',
      'W18-432',
      'W18-433',
      'W18-434',
      'W18-435',
      'W18-436',
      'W18-437',
      'W18-438',
      'W18-439',
      'W18-443',
    ],
    expanded: [
      'W18-444',
      'W18-445',
      'W18-446',
      'W18-447',
      'W18-448',
      'W18-449',
      'W18-450',
      'W18-451',
      'W18-452',
      'W18-453',
      'W18-454',
      'W18-455',
      'W18-456',
      'W18-460',
    ],
    inline: [
      'W18-461',
      'W18-462',
      'W18-463',
      'W18-464',
      'W18-465',
      'W18-466',
      'W18-467',
      'W18-468',
      'W18-469',
      'W18-470',
      'W18-471',
      'W18-472',
      'W18-473',
      'W18-477',
    ],
  }[mode]
  const inline = mode === 'inline'
  const expanded = mode === 'expanded'
  await workbench(
    async (ctx) => {
      const { page: p, sessionRow, windowWrites, interactionWrites, commandWrites } = ctx
      p.setDefaultTimeout(8000)
      await ctx.open()
      const panel = p.locator(inline ? '.inline-interaction' : '.interaction-dock')
      const active = inline ? panel.locator('.request-card').first() : panel
      const prompt = (text) => panel.getByText(text, { exact: true }).first()
      const badge = sessionRow('项目 A').locator('.red-dot.big')
      const counts = () => [windowWrites.length, interactionWrites.length, commandWrites.length]
      const present = async (kind, tag) => {
        const data = issue(ctx, kind, mode + '-' + tag)
        await prompt(data.first).waitFor()
        if (expanded) await button(panel, '输入').click()
        if (mode !== 'dock') await input(active).waitFor()
        return data
      }
      for (const [n, kind] of ['single', 'batch', 'async'].entries()) {
        for (const [j, how] of methods.entries()) {
          const tag = n * 3 + j
          const { first, second } = await present(kind, tag)
          if (kind === 'async') {
            if (mode === 'dock') await button(panel, '输入').click()
            await input(active).fill('保留答案')
            if (mode === 'dock') await button(panel, '收起交互面板').click()
          }
          const name = kind === 'async' ? localAsync : local
          const control = button(active, name)
          await control.evaluate((el) => {
            window.closingControl = el
          })
          await activate(control, how)
          if (kind === 'single') {
            await panel.waitFor({ state: 'detached' })
            await badge.waitFor()
            check(
              ids[tag],
              [
                await p.evaluate(() => document.activeElement === window.closingControl),
                await badge.isVisible(),
                counts(),
              ],
              [false, true, [0, 0, 0]],
            )
            continue
          }
          await prompt(second).waitFor()
          const remaining = [await prompt(first).count(), await prompt(second).isVisible()]
          await button(active, name).click()
          await panel.waitFor({ state: 'detached' })
          await badge.waitFor()
          const pending = await badge.isVisible()
          await button(p, '快捷处理 项目 A').click()
          await prompt(first).waitFor()
          if (!inline) await button(panel, '输入').click()
          await input(active).waitFor()
          check(
            ids[tag],
            [remaining, pending, await input(active).inputValue(), counts()],
            [[0, true], true, kind === 'async' ? '保留答案' : '', [0, 0, 0]],
          )
          // Close both locally before presenting an unrelated synthetic revision.
          await button(active, name).click()
          await prompt(second).waitFor()
          await button(active, name).click()
          await panel.waitFor({ state: 'detached' })
        }
      }
      for (const [i, how] of [...methods, 'tap'].entries()) {
        const { request } = await present('dismiss', 9 + i)
        if (mode !== 'dock') await input(active).fill('不随关闭发送')
        const close = button(active, closeAsync)
        const separate = await button(active, localAsync).isVisible()
        const previous = ctx.versions.east.revision
        const [response] = await Promise.all([
          p.waitForResponse(scope + request.key + '/responses'),
          p.waitForResponse(async (response) => {
            if (!response.url().endsWith('/targets/east/pending') || !response.ok()) return false
            const index = await response.json()
            return index.revision > previous && index.items.length === 0
          }),
          activate(close, how),
        ])
        await panel.waitFor({ state: 'detached' })
        const { key, target, body } = windowWrites.at(-1)
        check(
          ids[9 + i],
          [
            separate,
            response.request().method(),
            response.status(),
            target,
            key,
            body.dismiss,
            body.connectionEpoch,
            body.contextVersion === request.dismissVersion,
            Object.keys(body).sort(),
            await p.locator('.message.user:not([data-message-key])').count(),
            counts(),
          ],
          [
            true,
            'POST',
            200,
            'east',
            request.key,
            true,
            ctx.versions.east.epoch,
            true,
            ['connectionEpoch', 'contextVersion', 'dismiss', 'operationId'],
            0,
            [i + 1, 0, 0],
          ],
        )
      }
      const { second } = await present('batch', 13)
      await p.evaluate(() => {
        document.addEventListener(
          'keydown',
          (event) => {
            if (event.key === 'Escape') window.dismissKey = event
          },
          true,
        )
      })
      await button(active, local).focus()
      await p.keyboard.press('Escape')
      const consumed = await p.evaluate(() => window.dismissKey.defaultPrevented)
      if (!inline) {
        await prompt(second).waitFor()
        check(
          ids[13],
          [consumed, await panel.evaluate((el) => el === document.activeElement), counts()],
          [true, true, [4, 0, 0]],
        )
        await p.keyboard.press('Escape')
      }
      await panel.waitFor({ state: 'detached' })
      await badge.waitFor()
      check(
        ids[13],
        [
          consumed,
          await p.evaluate(() => window.dismissKey.defaultPrevented),
          ctx.controls.windowFixtures.east[0].questions.length,
          await badge.isVisible(),
          counts(),
        ],
        [true, true, 2, true, [4, 0, 0]],
      )
    },
    { hasTouch: true, personal: { revision: 1, settings: { autoInteractionPopup: !inline } } },
  )
}
