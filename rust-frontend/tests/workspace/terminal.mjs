import assert from 'node:assert/strict'
import { EventEmitter, once } from 'node:events'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'
import { commonSessionActions, openSessionMenu } from '../session-inspection.mjs'

const resumeCommand = "codex resume --remote 'unix:///fixture/runtime/remote socket.sock' shared\r"
const inspectionWarning = '终端状态未知，已保留上次记录。'

const key = (panel, name) => panel.getByRole('button', { name, exact: true })
async function toggleMenu(panel, slot = 1) {
  await key(panel, `终端 ${slot} 管理`).tap()
}

async function terminalReport(page) {
  const menu = await openSessionMenu(page)
  const group = commonSessionActions(menu)
  await group.waitFor()
  return group.locator('.terminal-summary')
}

async function assertPtyKey(panel, frames, name, expected, touch) {
  const button = panel.getByRole('button', { name, exact: true })
  const offset = frames.length
  if (touch) await button.tap()
  else await button.click()
  for (let i = 0; i < 100 && frames.length === offset; i++) await panel.page().waitForTimeout(20)
  assert.deepEqual(frames.splice(offset), [expected], name + ' must send one PTY frame')
}

async function assertDirectInput(panel, frames, touch) {
  const page = panel.page()
  await page.evaluate(() => {
    window.clipboardCalls = []
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        readText: async () => {
          window.clipboardCalls.push('read')
          return 'unrelated'
        },
        writeText: async () => window.clipboardCalls.push('write'),
      },
    })
  })
  try {
    await assertPtyKey(panel, frames, '恢复会话', resumeCommand, touch)
    assert.deepEqual(await page.evaluate(() => window.clipboardCalls), [])
    if (touch) {
      await key(panel, '系统键盘').tap()
      assert.equal(await panel.locator('.native-input:focus').count(), 1)
    }
    await assertPtyKey(panel, frames, '回车', '\r', touch)
    assert.equal(await panel.locator('.native-input:focus').count(), 0)
    assert.deepEqual(await page.evaluate(() => window.clipboardCalls), [])
  } finally {
    await page.evaluate(() => delete navigator.clipboard)
  }
}

for (const scenario of [
  'control-only hint',
  'server refusal during cold load',
  'pagehide during cold load',
]) {
  test('terminal: ' + scenario, async () => {
    const restricted = scenario === 'control-only hint'
    await withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        page.setDefaultTimeout(5000)
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        await ctx.sessionRow('项目 A').click()
        let sockets = 0,
          chunks = 0,
          opens = 0,
          closed = 0,
          release
        const held = new Promise((resolve) => {
          release = resolve
        })
        await page.route('**/SshTerminal-*.js', async (route) => {
          chunks++
          await held
          await route.continue()
        })
        await page.routeWebSocket('**/api/v2/terminal', (ws) => {
          sockets++
          ws.onClose(() => closed++)
          ws.onMessage((raw) => {
            if (typeof raw === 'string' && JSON.parse(raw).type === 'open') {
              opens++
              ws.send(JSON.stringify({ type: 'error', code: 'restricted' }))
            }
          })
        })
        const pane = page.getByRole('region', { name: 'SSH 终端' })
        try {
          await page.getByRole('button', { name: 'SSH 终端', exact: true }).click()
          if (restricted) {
            await page.getByText('此连接仅支持 Codex，无法打开 SSH 终端。', { exact: true }).waitFor()
            assert.deepEqual([sockets, chunks, await pane.count()], [0, 0, 0])
            return
          }
          for (let i = 0; i < 100 && (!sockets || !chunks); i++) await page.waitForTimeout(20)
          assert.deepEqual([sockets, chunks, opens], [1, 1, 0])
          if (scenario.startsWith('pagehide')) {
            await page.evaluate(() => window.dispatchEvent(new Event('pagehide')))
            for (let i = 0; i < 100 && !closed; i++) await page.waitForTimeout(20)
            assert.deepEqual([closed, opens, await pane.count()], [1, 0, 0])
            return
          }
        } finally {
          release()
        }
        await pane
          .getByRole('status')
          .filter({ hasText: '此连接仅支持 Codex，无法打开 SSH 终端。' })
          .waitFor()
        assert.equal(await pane.getByText(/正在核对|正在连接|连接中/).count(), 0)
        assert.equal(opens, 1)
      },
      { terminal: true, controlOnly: restricted ? 'east' : undefined },
    )
  })
}

for (const width of [1280, 375]) {
  test('terminal: system paste never sends Ctrl+V before bracketed text ' + width, async () => {
    await withWorkspaceFixture(
      async (ctx) => {
        const { page } = ctx
        page.setDefaultTimeout(5000)
        const frames = []
        await page.routeWebSocket('**/api/v2/terminal', (ws) =>
          ws.onMessage((raw) => {
            if (typeof raw !== 'string') frames.push(raw.toString())
            else if (JSON.parse(raw).type === 'open') {
              ws.send(
                JSON.stringify({
                  type: 'ready',
                  user: 'test',
                  host: 'host.invalid',
                  port: 22,
                  cwd: '/fixture',
                }),
              )
              ws.send(Buffer.from('\x1b[?2004hpaste-ready'))
            }
          }),
        )
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        await ctx.sessionRow('项目 A').click()
        await page.getByRole('button', { name: 'SSH 终端', exact: true }).click()
        const panel = page.getByRole('region', { name: 'SSH 终端' })
        await panel.getByText('paste-ready', { exact: false }).first().waitFor()
        const field = panel.locator(width < 760 ? '.native-input' : '.xterm-helper-textarea')
        await assertDirectInput(panel, frames, width < 760)
        if (width < 760) await key(panel, '系统键盘').tap()
        else await field.focus()
        // Starting an IME edit while the endpoint is checked must retire the
        // pending command even before the first character reaches the PTY.
        const endpoint = '**/targets/east/status'
        await page.route(
          endpoint,
          async (route) => {
            await field.dispatchEvent('compositionstart')
            await route.fallback()
          },
          { times: 1 },
        )
        const [checked] = await Promise.all([
          page.waitForResponse(endpoint),
          panel.getByRole('button', { name: '恢复会话' }).click(),
        ])
        assert.equal(checked.status(), 200)
        await panel.getByRole('button', { name: '恢复会话', disabled: false }).waitFor()
        await field.dispatchEvent('compositionend')
        assert.deepEqual(frames, [])
        assert.ok(await field.evaluate((el) => document.activeElement === el))
        if (process.env.PLAYWRIGHT_BROWSER !== 'webkit') {
          await page.evaluate(() => navigator.clipboard.writeText('native'))
          await page.keyboard.press('Control+v')
        } else {
          await field.evaluate((el) => {
            const key = new KeyboardEvent('keydown', {
              ctrlKey: true,
              key: 'v',
              bubbles: true,
              cancelable: true,
            })
            el.dispatchEvent(key)
            if (key.defaultPrevented) throw new Error('native paste suppressed')
            const paste = new Event('paste', { cancelable: true, bubbles: true })
            Object.defineProperty(paste, 'clipboardData', { value: { getData: () => 'native' } })
            el.dispatchEvent(paste)
          })
        }
        const bracket = (text) => '\x1b[200~' + text + '\x1b[201~'
        await page.waitForTimeout(150)
        assert.equal(frames.join(''), bracket('native'))
        if (width < 760) {
          await page.evaluate(() =>
            Object.defineProperty(navigator, 'clipboard', { value: { readText: async () => 'mobile' } }),
          )
          await panel.getByRole('button', { name: 'Ctrl', exact: true }).tap()
          await page.keyboard.insertText('v')
          await page.waitForTimeout(150)
          assert.equal(frames.join(''), bracket('native') + bracket('mobile'))
        }
        if (width < 760) await toggleMenu(panel)
        await panel.getByRole('button', { name: '断开终端' }).click()
      },
      {
        terminal: true,
        hasTouch: width < 760,
        viewport: { width, height: 720 },
        personal: { revision: 1, settings: { terminalPasteEnter: false } },
      },
    )
  })
}

for (const width of [1280, 375, 390]) {
  test('terminal: separate floating shell, paste and preserved draft ' + width, async () => {
    await withWorkspaceFixture(
      async (ctx) => {
        const { page, sessionRow } = ctx
        page.setDefaultTimeout(6500)
        await page.setViewportSize({ width, height: 800 })
        const frames = []
        const controls = []
        let opened = 0,
          closed = 0
        await page.routeWebSocket('**/api/v2/terminal', (ws) => {
          opened++
          ws.onClose(() => closed++)
          ws.onMessage((raw) => {
            if (typeof raw !== 'string') {
              frames.push(raw.toString())
              return
            }
            const frame = JSON.parse(raw)
            controls.push(frame)
            if (frame.type === 'open') {
              assert.equal(frame.targetId, 'east')
              assert.equal(frame.threadId, 'shared')
              ws.send(
                JSON.stringify({
                  type: 'ready',
                  user: 'fixture',
                  host: 'host.invalid',
                  port: 22,
                  cwd: '/fixture',
                }),
              )
              ws.send(Buffer.from('fixture-output\r\n'))
            }
          })
        })
        ctx.updateAttention(false, undefined, false)
        await loginWorkspace(ctx)
        if (width < 760) {
          await page.getByRole('button', { name: '展开导航侧栏', exact: true }).click()
          await page
            .getByRole('dialog', { name: '导航侧栏' })
            .getByRole('button', { name: '系统设置' })
            .click()
          const settings = page.getByRole('dialog', { name: '系统设置' })
          await settings.getByRole('tab', { name: '终端', exact: true }).click()
          const section = settings.getByRole('tabpanel', { name: '终端', exact: true })
          assert.ok(await section.getByRole('switch', { name: '系统粘贴前提示' }).isChecked())
          assert.equal(
            await section.getByRole('switch', { name: '粘贴后自动回车', checked: true }).count(),
            1,
          )
          await settings.getByRole('button', { name: '保存设置' }).click()
          await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
          await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
          await settings.waitFor({ state: 'detached' })
        }
        await sessionRow('项目 A').click()
        const input = page.getByLabel('会话消息输入')
        await input.fill('terminal draft')
        assert.equal(
          await page.evaluate(() =>
            performance.getEntriesByType('resource').some((r) => r.name.includes('SshTerminal')),
          ),
          false,
        )
        const buttons = await page.locator('.chat-header .header-more').evaluateAll((items) =>
          items.map((el) => {
            const box = el.getBoundingClientRect()
            return {
              label: el.getAttribute('aria-label'),
              left: box.left,
              right: box.right,
              icon: el.querySelector('svg').getBoundingClientRect().width,
            }
          }),
        )
        assert.deepEqual(
          buttons.map((b) => b.label),
          width > 760
            ? ['工作计划', 'SSH 终端', '窗口内全屏', '当前会话更多操作']
            : ['工作计划', 'SSH 终端', '当前会话更多操作'],
        )
        assert.ok(buttons.every((button, i) => button.right <= (buttons[i + 1]?.left ?? width)))
        assert.equal(buttons[0].icon, 26)
        assert.equal(buttons[0].icon, buttons[1].icon)
        assert.equal(await page.locator('.chat-header .plan-toggle').innerText(), '')
        const open = page.getByRole('button', { name: 'SSH 终端', exact: true })
        await open.click()
        const panel = page.getByRole('region', { name: 'SSH 终端' })
        await panel.getByText('fixture@host.invalid:22').waitFor()
        await assertDirectInput(panel, frames, width < 760)
        const enter = panel.getByRole('button', { name: '回车', exact: true })
        assert.equal(await enter.evaluate((el) => el.parentElement.className), width < 760 ? 'aux' : 'tools')
        const endButtons = panel.locator('header button')
        assert.equal(await endButtons.last().getAttribute('aria-label'), '收起终端')
        if (width >= 760) assert.equal(await endButtons.nth(-2).getAttribute('aria-label'), '断开终端')
        else {
          assert.equal(await key(panel, '断开终端').count(), 0)
          assert.equal(await key(panel, '终端 1 管理').getAttribute('aria-expanded'), 'false')
        }
        const expand = panel.getByRole('button', { name: '最大化终端' })
        if (width >= 760) {
          const header = page.locator('.chat-header').getByRole('button', { name: '窗口内全屏' })
          const icon = async (b) => b.locator('svg path').getAttribute('d')
          assert.equal(await icon(expand), await icon(header))
          await expand.click()
          assert.equal(await header.getAttribute('aria-pressed'), 'false')
          assert.equal(await page.locator('.workspace.chat-fullscreen').count(), 0)
          const restore = panel.getByRole('button', { name: '还原终端' })
          assert.equal(await restore.getAttribute('aria-pressed'), 'true')
          assert.notEqual(await icon(restore), await icon(header))
          await restore.click()
          await expand.waitFor()
          assert.equal(await input.inputValue(), 'terminal draft')
        } else assert.equal(await expand.count(), 0)
        const target = panel.locator(width < 760 ? '.native-input' : 'textarea.xterm-helper-textarea')
        if (width < 760) await key(panel, '系统键盘').tap()
        else await target.focus()
        await page.keyboard.press('Control+c')
        const systemPaste = async () => {
          if (width < 760 && !(await panel.locator('.native-input:focus').count()))
            await key(panel, '系统键盘').tap()
          await target.evaluate((el) => {
            const data = new DataTransfer()
            data.setData('text/plain', 'a\nb\n')
            const ev = new Event('paste', { bubbles: true, cancelable: true })
            Object.defineProperty(ev, 'clipboardData', { value: data })
            el.dispatchEvent(ev)
          })
        }
        await systemPaste()
        const dialog = panel.getByRole('dialog', { name: '确认粘贴' })
        const skip = dialog.getByRole('checkbox', { name: '不再提示' })
        const savedPrompt = () =>
          page.evaluate(() => {
            const key = Object.keys(localStorage).find((k) =>
              k.startsWith('codex-rc.workspace.appearance.v1:'),
            )
            return JSON.parse(localStorage.getItem(key)).confirmSystemPaste
          })
        assert.ok(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth))
        assert.equal(await skip.isChecked(), false)
        await skip.check()
        await dialog.getByRole('button', { name: '取消' }).click()
        assert.equal(await savedPrompt(), true)
        assert.deepEqual(frames, ['\x03'])
        await systemPaste()
        await panel.getByText('确认粘贴', { exact: true }).waitFor()
        assert.deepEqual(frames, ['\x03'])
        assert.equal(await panel.getByRole('button', { name: '去掉末尾换行' }).count(), 0)
        assert.equal(await skip.isChecked(), false)
        await skip.check()
        const saved = page.waitForResponse(
          (r) => r.url().endsWith('/api/v2/appearance') && r.request().method() === 'PUT',
        )
        await panel.getByRole('button', { name: '原样发送' }).click()
        assert.equal((await (await saved).json()).settings.confirmSystemPaste, false)
        await page.waitForFunction(() => {
          const key = Object.keys(localStorage).find((k) => k.startsWith('codex-rc.workspace.appearance.v1:'))
          return JSON.parse(localStorage.getItem(key)).confirmSystemPaste === false
        })
        const staleEnter = await enter.elementHandle()
        await panel.getByRole('button', { name: '收起终端' }).click()
        await panel.waitFor({ state: 'hidden' })
        // The PTY is still alive. A late click on its hidden toolbar must be inert.
        await staleEnter.evaluate((el) => el.click())
        assert.equal(await page.locator('.terminal-chip').count(), 0)
        await open.click()
        await panel.waitFor()
        assert.equal(opened, 1)
        assert.equal(frames.join(''), '\x03a\rb\r')
        assert.equal(await input.inputValue(), 'terminal draft')
        if (width < 760) {
          assert.equal((await panel.boundingBox()).width, width)
          const ime = panel.getByLabel('终端输入', { exact: true })
          const screen = panel.locator('.screen')
          await screen.tap()
          assert.ok(await ime.evaluate((el) => document.activeElement !== el))
          await key(panel, '系统键盘').tap()
          assert.ok(await ime.evaluate((el) => document.activeElement === el))
          const [up, down, submit] = await Promise.all(
            ['↑', '↓', '回车'].map((name) => key(panel, name).boundingBox()),
          )
          // Firefox reports the two edges of a shared boundary with slightly different rounding.
          assert.ok(up.y === down.y && up.x + up.width <= down.x + 0.01)
          assert.ok(submit.y === up.y && up.x + up.width <= submit.x && submit.x + submit.width <= width)
          assert.equal(frames.join(''), '\x03a\rb\r')
          await ime.evaluate((el) => {
            el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
            el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, isComposing: true }))
            el.value = 'pin'
            el.dispatchEvent(
              new InputEvent('input', {
                data: 'pin',
                isComposing: true,
                inputType: 'insertCompositionText',
                bubbles: true,
              }),
            )
          })
          await enter.tap()
          await panel.getByRole('button', { name: '恢复会话' }).tap()
          assert.ok(await ime.evaluate((el) => document.activeElement === el))
          assert.equal(frames.join(''), '\x03a\rb\r')
          await ime.evaluate((el) => {
            el.value = '拼音'
            el.dispatchEvent(new CompositionEvent('compositionend', { data: '拼音', bubbles: true }))
            el.dispatchEvent(
              new InputEvent('input', { data: '拼音', inputType: 'insertFromComposition', bubbles: true }),
            )
          })
          await page.waitForTimeout(50)
          await page.keyboard.type('x')
          await page.keyboard.press('Backspace')
          await page.keyboard.press('Enter')
          await page.waitForTimeout(100)
          assert.equal(frames.join(''), '\x03a\rb\r拼音x\x7f\r')
          assert.equal(await ime.inputValue(), '')
          assert.ok(await ime.evaluate((el) => document.activeElement !== el))
          for (const kind of ['insertLineBreak', 'insertParagraph']) {
            await key(panel, '系统键盘').tap()
            assert.ok(await ime.evaluate((el) => document.activeElement === el))
            await ime.evaluate((el, inputType) => {
              el.dispatchEvent(new InputEvent('beforeinput', { inputType, bubbles: true, cancelable: true }))
            }, kind)
            assert.ok(await ime.evaluate((el) => document.activeElement !== el))
          }
          await page.waitForTimeout(100)
          assert.equal(frames.join(''), '\x03a\rb\r拼音x\x7f\r\r\r')
          await key(panel, '系统键盘').tap()
          await key(panel, '更多按键').tap()
          await key(panel, 'Ctrl+C').tap()
          await page.waitForTimeout(100)
          assert.equal(frames.at(-1), '\x03')
          assert.ok(await ime.evaluate((el) => document.activeElement === el))
          for (const name of ['↑', '←', '↓', '→']) {
            await panel.getByRole('button', { name, exact: true }).tap()
          }
          await page.waitForTimeout(100)
          assert.equal(frames.slice(-4).join(''), '\x1b[A\x1b[D\x1b[B\x1b[C')
          assert.ok(await ime.evaluate((el) => document.activeElement === el))
          const alt = panel.getByRole('button', { name: 'Alt', exact: true })
          await alt.tap()
          assert.equal(await alt.getAttribute('aria-pressed'), 'true')
          await assertPtyKey(panel, frames, '回车', '\r', true)
          assert.equal(await alt.count(), 0)
          assert.ok(await ime.evaluate((el) => document.activeElement !== el))
          assert.ok(await panel.evaluate((el) => el.scrollWidth <= el.clientWidth))
          await page.goBack()
          await panel.waitFor({ state: 'hidden' })
          assert.equal(await page.locator('.terminal-chip').count(), 0)
          await open.click()
          await key(panel, '系统键盘').tap()
          const ctrl = key(panel, 'Ctrl')
          assert.equal(await ctrl.getAttribute('aria-pressed'), 'false')
          await ctrl.click()
          assert.equal(await ctrl.getAttribute('aria-pressed'), 'true')
          await page.keyboard.press('d')
          await panel.getByRole('button', { name: 'Esc', exact: true }).click()
          await page.setViewportSize({ width: 740, height: 340 })
          await page.waitForTimeout(200)
          assert.equal((await panel.boundingBox()).height, 340)
          assert.equal(frames.slice(-2).join(''), '\x04\x1b')
          assert.equal(opened, 1)
        }
        await page.setViewportSize({ width: width === 1280 ? 800 : 320, height: 590 })
        await page.waitForTimeout(300)
        assert.ok(
          await enter.evaluate((el) => {
            const b = el.getBoundingClientRect()
            return (
              b.left >= 0 &&
              b.right <= innerWidth &&
              b.bottom <= innerHeight &&
              el.scrollWidth <= el.clientWidth
            )
          }),
        )
        assert.ok(controls.some((x) => x.type === 'resize'))
        const pasteButton = panel.getByRole('button', { name: '粘贴', exact: true })
        assert.equal(await pasteButton.count(), 1)
        assert.equal(await panel.getByRole('button', { name: '复制', exact: true }).count(), 0)
        if (width < 760) await toggleMenu(panel)
        assert.equal(await panel.getByRole('button', { name: '添加终端' }).count(), 1)
        if (width < 760) await toggleMenu(panel)
        assert.equal(await endButtons.last().innerText(), '收起')
        assert.ok(
          await pasteButton.evaluate((el) => {
            const nextButton = el.nextElementSibling
            const bar = el.parentElement
            return (
              bar.tagName === 'HEADER' &&
              bar.scrollWidth <= bar.clientWidth &&
              !bar.textContent.includes('已连接') &&
              nextButton?.tagName === 'BUTTON' &&
              el.getBoundingClientRect().right <= nextButton.getBoundingClientRect().left &&
              bar.lastElementChild.getBoundingClientRect().right <= window.innerWidth
            )
          }),
        )
        await page.evaluate(() => {
          const texts = ['echo fixture', 'first\nsecond\n', 'third\r\n', 'plain', 'run']
          Object.defineProperty(navigator, 'clipboard', {
            configurable: true,
            value: { readText: async () => texts.shift() },
          })
        })
        const before = frames.join('')
        const pressPaste = () => (width < 760 ? pasteButton.tap() : pasteButton.click())
        let expected = before
        async function pasteOnce(text) {
          await pressPaste()
          await page.waitForTimeout(100)
          assert.equal(await panel.getByRole('dialog', { name: '确认粘贴' }).count(), 0)
          expected += text
          assert.equal(frames.join(''), expected)
        }
        await pasteOnce('echo fixture\r')
        if (width < 760) assert.equal(await panel.locator('.native-input:focus').count(), 0)
        await pasteOnce('first\rsecond\r')
        await pasteOnce('third\r')
        await systemPaste()
        await page.waitForTimeout(100)
        assert.equal(await dialog.count(), 0)
        expected += 'a\rb\r'
        assert.equal(frames.join(''), expected)
        if (width === 1280) {
          async function toggleEnter(checked) {
            await panel.getByLabel('收起终端').click()
            await page.setViewportSize({ width: 1280, height: 800 })
            await page.getByRole('button', { name: '系统设置', exact: true }).click()
            const settings = page.getByRole('dialog', { name: '系统设置' })
            await settings.getByRole('tab', { name: '终端', exact: true }).click()
            const prompt = settings.getByRole('switch', { name: '系统粘贴前提示' })
            assert.equal(await prompt.isChecked(), checked)
            if (!checked) await prompt.check()
            const submit = settings.getByRole('switch', { name: '粘贴后自动回车' })
            assert.equal(await submit.isChecked(), !checked)
            await submit.click()
            await settings.getByRole('button', { name: '保存设置' }).click()
            await settings.getByRole('status').filter({ hasText: '已保存' }).waitFor()
            await settings.getByRole('button', { name: '关闭设置', exact: true }).click()
            await settings.waitFor({ state: 'detached' })
            await open.click()
          }
          await toggleEnter(false)
          assert.equal(await savedPrompt(), true)
          await systemPaste()
          await dialog.getByRole('button', { name: '取消' }).click()
          assert.equal(frames.join(''), expected)
          await pasteOnce('plain')
          await toggleEnter(true)
          await pasteOnce('run\r')
          await target.evaluate((el) => {
            const e = new Event('paste', { cancelable: true, bubbles: true })
            Object.defineProperty(e, 'clipboardData', { value: { getData: () => 'system' } })
            el.dispatchEvent(e)
          })
          await page.waitForTimeout(100)
          assert.equal(frames.join(''), expected + 'system')
          assert.equal(opened, 1)
        }
        if (width < 760) await toggleMenu(panel)
        await panel.getByRole('button', { name: '断开终端' }).click()
        await panel.waitFor({ state: 'detached' })
        for (let i = 0; i < 30 && !closed; i++) await page.waitForTimeout(40)
        assert.equal(closed, 1)
        assert.equal(ctx.commandWrites.length, 0)
      },
      { terminal: true, hasTouch: width < 760 },
    )
  })
}

test('terminal: only a confirmed end targets the selected persistent instance', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, sessionRow } = ctx
      page.setDefaultTimeout(5000)
      const opened = []
      const ended = []
      const instances = { 1: 'a'.repeat(32) }
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onMessage((raw) => {
          if (typeof raw !== 'string') return
          const frame = JSON.parse(raw)
          if (frame.type === 'open') {
            opened.push(frame.slot)
            const slot = frame.slot || 1
            instances[slot] ??= 'b'.repeat(32)
            ws.send(
              JSON.stringify({
                type: 'ready',
                user: 'fixture',
                host: 'fixture.invalid',
                port: 22,
                slot,
                instances,
                persistent: true,
                resumed: slot === 1,
              }),
            )
            ws.send(JSON.stringify({ type: 'status', state: 'active' }))
          } else if (frame.type === 'end') {
            ended.push(frame.instance)
            ws.send(JSON.stringify({ type: 'ended' }))
          }
        })
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').click()
      const open = page.getByRole('button', { name: 'SSH 终端', exact: true })
      const panel = page.getByRole('region', { name: 'SSH 终端' })
      await open.click()
      await toggleMenu(panel)
      await panel.getByText('已接回持久终端').waitFor()
      await panel.getByLabel('添加终端').click()
      await toggleMenu(panel, 2)
      await panel.getByRole('button', { name: '终端 2', pressed: true }).waitFor()
      await panel.getByRole('button', { name: '终端 1' }).click()
      await panel.getByLabel('收起终端').click()
      await panel.waitFor({ state: 'hidden' })
      await open.click()
      assert.deepEqual(opened, [0, 2])
      await toggleMenu(panel)
      await panel.getByText('已接回持久终端').waitFor()
      page.once('dialog', (dialog) => dialog.dismiss())
      await panel.getByLabel('断开终端').click()
      assert.deepEqual(ended, [])
      page.once('dialog', (dialog) => dialog.accept())
      await panel.getByLabel('断开终端').click()
      await panel.waitFor({ state: 'hidden' })
      assert.deepEqual(ended, [instances[1]])
      await open.click()
      await toggleMenu(panel, 2)
      await panel.getByRole('button', { name: '终端 2', pressed: true }).waitFor()
      assert.deepEqual(opened, [0, 2])
    },
    { terminal: true, hasTouch: true, viewport: { width: 375, height: 720 } },
  ))

test('terminal: manual reconnect keeps the exact instance and never replays PTY input', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      page.setDefaultTimeout(5000)
      const instance = 'd'.repeat(32)
      const opened = []
      const input = []
      let socket
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        socket = ws
        ws.onMessage((raw) => {
          if (typeof raw !== 'string') return input.push(raw.toString())
          const frame = JSON.parse(raw)
          if (frame.type !== 'open') return
          opened.push([frame.slot, frame.instance])
          ws.send(
            JSON.stringify({
              type: 'ready',
              user: 'fixture',
              host: 'fixture.invalid',
              port: 22,
              slot: 3,
              instances: { 3: instance },
              persistent: true,
              resumed: true,
            }),
          )
        })
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').click()
      await page.getByRole('button', { name: 'SSH 终端', exact: true }).click()
      const panel = page.getByRole('region', { name: 'SSH 终端' })
      await toggleMenu(panel, 3)
      await panel.getByText('已接回持久终端').waitFor()
      await toggleMenu(panel, 3)
      await panel.getByRole('button', { name: 'Esc', exact: true }).click()
      await page.waitForTimeout(150)
      assert.deepEqual(input, ['\x1b'])
      await socket.close()
      await panel.getByRole('button', { name: '回车', disabled: true }).waitFor()
      assert.equal(await panel.getByRole('button', { name: '恢复会话' }).count(), 0)
      await panel.getByRole('button', { name: '接回终端' }).click()
      await toggleMenu(panel, 3)
      await panel.getByRole('button', { name: '添加终端' }).waitFor()
      assert.deepEqual(opened, [
        [0, undefined],
        [3, instance],
      ])
      assert.deepEqual(input, ['\x1b'])
    },
    { terminal: true, hasTouch: true, viewport: { width: 375, height: 720 } },
  ))

test('terminal: remembered slots are passive until opened, refresh never attaches a sibling', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a, sessionRow } = ctx
      page.setDefaultTimeout(5000)
      const first = { slot: 1, instance: 'a'.repeat(32), state: 'idle', confirmedAt: 1720000000000 }
      const second = { ...first, slot: 3, instance: 'b'.repeat(32), state: 'active' }
      a.terminalSlots = [second, first]
      const requests = []
      let sockets = 0
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        sockets++
        ws.onMessage((raw) => {
          assert.equal(typeof raw, 'string')
          const frame = JSON.parse(raw)
          if (frame.type === 'close' || frame.type === 'resize') return
          requests.push(frame)
          if (frame.type === 'open') {
            assert.equal(frame.slot, 1)
            assert.equal(frame.instance, first.instance)
            ws.send(
              JSON.stringify({
                type: 'ready',
                slot: 1,
                persistent: true,
                resumed: true,
                inspect: true,
                user: 'fixture',
                host: 'host.invalid',
                port: 22,
                instances: { 1: first.instance, 3: second.instance },
              }),
            )
            ws.send(JSON.stringify({ type: 'status', state: first.state, slots: [first, second] }))
          } else {
            assert.deepEqual(frame, { type: 'inspect' })
            ws.send(
              JSON.stringify({
                type: 'inventory',
                slots:
                  requests.length === 2
                    ? null
                    : [first, { ...second, state: 'ended', confirmedAt: second.confirmedAt + 1000 }],
              }),
            )
          }
        })
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      assert.equal(await page.locator('.terminal-summary').count(), 0)
      await sessionRow('项目 A').click()
      const observed = await terminalReport(page)
      await observed.filter({ hasText: /终端 ×2 · 运行中 · 上次确认/ }).waitFor()
      await page.reload()
      await page.getByRole('button', { name: 'SSH 终端', exact: true }).waitFor()
      await terminalReport(page)
      await observed.filter({ hasText: /终端 ×2 · 运行中/ }).waitFor()
      await key(page, '关闭会话管理').click()
      assert.equal(sockets, 0)
      await page.getByRole('button', { name: 'SSH 终端', exact: true }).click()
      const panel = page.getByRole('region', { name: 'SSH 终端' })
      await toggleMenu(panel)
      await panel.getByRole('button', { name: '终端 1', pressed: true }).waitFor()
      const refresh = panel.getByRole('button', { name: '刷新终端状态' })
      await refresh.click()
      await panel.getByText('状态未知，已保留上次记录。').waitFor()
      await panel.getByRole('button', { name: '终端 3' }).waitFor()
      await refresh.click()
      await panel.getByRole('button', { name: '终端 3' }).waitFor({ state: 'detached' })
      await panel.locator('.inventory summary').click()
      await panel.getByText('终端 3 · 已结束', { exact: true }).waitFor()
      assert.equal(await panel.locator('.inventory').evaluate((el) => el.scrollWidth <= el.clientWidth), true)
      assert.deepEqual(
        requests.map((row) => row.type),
        ['open', 'inspect', 'inspect'],
      )
      assert.equal(sockets, 1)
      await panel.getByLabel('收起终端').click()
      await terminalReport(page)
      await observed.filter({ hasText: /终端 ×1 · 前台空闲/ }).waitFor()
      await key(page, '关闭会话管理').click()
      await ctx.showSessionList()
      assert.equal(
        await sessionRow('项目 A')
          .getByText(/上次确认/)
          .count(),
        0,
      )
    },
    { terminal: true, hasTouch: true, viewport: { width: 320, height: 620 } },
  ))

test('terminal: a stale slot needs an explicit inspection and choice before attaching the replacement', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a, sessionRow } = ctx
      page.setDefaultTimeout(5000)
      const stale = { slot: 2, instance: 'c'.repeat(32), state: 'active', confirmedAt: 1720000000000 }
      const fresh = {
        ...stale,
        instance: 'd'.repeat(32),
        state: 'idle',
        confirmedAt: stale.confirmedAt + 1000,
      }
      a.terminalSlots = [stale]
      const requests = []
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onMessage((raw) => {
          assert.equal(typeof raw, 'string')
          const frame = JSON.parse(raw)
          if (frame.type === 'close' || frame.type === 'resize') return
          requests.push(frame)
          if (frame.type === 'inspect') {
            assert.deepEqual(Object.keys(frame).sort(), ['epoch', 'pageId', 'targetId', 'threadId', 'type'])
            assert.deepEqual([frame.threadId, frame.targetId, frame.epoch], [a.id, 'east', 'east-epoch'])
            ws.send(JSON.stringify({ type: 'inventory', slots: [fresh] }))
          } else if (frame.type === 'end') {
            assert.equal(frame.instance, fresh.instance)
            ws.send(JSON.stringify({ type: 'ended', confirmedAt: fresh.confirmedAt + 1000 }))
          } else if (frame.instance === stale.instance) {
            ws.send(JSON.stringify({ type: 'error', code: 'slot' }))
          } else {
            assert.equal(frame.instance, fresh.instance)
            ws.send(
              JSON.stringify({
                type: 'ready',
                slot: 2,
                persistent: true,
                resumed: true,
                inspect: true,
                user: 'fixture',
                host: 'host.invalid',
                port: 22,
                instances: { 2: fresh.instance },
              }),
            )
          }
        })
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').click()
      await page.getByRole('button', { name: 'SSH 终端', exact: true }).click()
      const panel = page.getByRole('region', { name: 'SSH 终端' })
      await panel.getByText(/终端列表已变化/).waitFor()
      await panel.getByRole('button', { name: '刷新终端状态' }).click()
      const replace = panel.getByRole('button', { name: '接入新实例 2' })
      await replace.waitFor()
      assert.equal(await panel.getByRole('button', { name: '接回终端' }).count(), 0)
      assert.deepEqual(
        requests.map((row) => row.type),
        ['open', 'inspect'],
      )
      await replace.click()
      await panel.getByText('已接回持久终端').waitFor()
      page.once('dialog', (dialog) => dialog.accept())
      await panel.getByLabel('断开终端').click()
      await panel.waitFor({ state: 'detached' })
      assert.equal(await (await terminalReport(page)).count(), 0)
      assert.equal(
        await sessionRow('项目 A')
          .getByText(/已结束|上次确认/)
          .count(),
        0,
      )
      assert.deepEqual(
        requests.map((row) => row.type),
        ['open', 'inspect', 'open', 'end'],
      )
    },
    { terminal: true },
  ))

test('terminal: mobile interactions refresh without a PTY, hide the last ended slot and ignore a stale page', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a, sessionRow, versions, publish } = ctx
      page.setDefaultTimeout(5000)
      const status = { slot: 2, instance: 'e'.repeat(32), state: 'active', confirmedAt: 1720000000000 }
      a.terminalSlots = [status]
      const requests = []
      let responder
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onMessage((raw) => {
          assert.equal(typeof raw, 'string')
          const frame = JSON.parse(raw)
          assert.deepEqual(Object.keys(frame).sort(), ['epoch', 'pageId', 'targetId', 'threadId', 'type'])
          assert.equal(frame.type, 'inspect')
          requests.push(frame)
          responder = ws
        })
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const row = sessionRow('项目 A')
      assert.equal(await row.getByText(/上次确认/).count(), 0)
      assert.ok(await row.evaluate((element) => element.scrollWidth <= element.clientWidth))
      await row.tap()
      const button = await terminalReport(page)
      await button.waitFor()
      assert.match(await button.getAttribute('aria-label'), /刷新终端状态.*运行中/)
      assert.equal(requests.length, 0)
      assert.ok(await button.evaluate((element) => element.scrollWidth <= element.clientWidth))
      await button.tap()
      await button.filter({ hasText: /正在核对终端/ }).waitFor()
      for (let n = 0; n < 100 && !responder; n++) await page.waitForTimeout(20)
      assert.equal(requests.length, 1)
      assert.equal(requests[0].targetId, 'east')
      assert.equal(requests[0].threadId, 'shared')
      assert.ok(await button.isDisabled())
      responder.send(
        JSON.stringify({
          type: 'inventory',
          slots: [{ ...status, state: 'idle', confirmedAt: status.confirmedAt + 1000 }],
        }),
      )
      await button.filter({ hasText: /前台空闲/ }).waitFor()
      assert.equal(requests.length, 1)
      responder = undefined
      await button.tap()
      for (let n = 0; n < 100 && !responder; n++) await page.waitForTimeout(20)
      responder.send(
        JSON.stringify({
          type: 'inventory',
          slots: [{ ...status, state: 'ended', confirmedAt: status.confirmedAt + 2000 }],
        }),
      )
      await button.waitFor({ state: 'detached' })
      // Observe the refreshed catalog in the menu, independent of the path
      // used to publish loaded threads or a complete page.
      a.title = '项目 A 已刷新'
      versions.east.revision++
      publish()
      await page
        .getByRole('dialog', { name: '会话管理' })
        .getByRole('heading', { name: a.title, exact: true })
        .waitFor({ timeout: 12_000 })
      await key(page, '关闭会话管理').tap()
      assert.equal(await (await terminalReport(page)).count(), 0)
      assert.equal(await page.getByRole('region', { name: 'SSH 终端' }).count(), 0)
      assert.equal(await page.locator('.row-quick-actions').count(), 0)
      assert.equal(
        await page.evaluate(() =>
          performance.getEntriesByType('resource').some((asset) => asset.name.includes('SshTerminal')),
        ),
        false,
      )
      assert.equal(requests.length, 2)
    },
    { terminal: true, hasTouch: true, viewport: { width: 320, height: 600 } },
  ))

test('terminal: opening a menu with only ended slots is silent, closing a live menu cancels inspection', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a, b, sessionRow } = ctx
      page.setDefaultTimeout(6000)
      const slot = { slot: 1, instance: 'b'.repeat(32), state: 'ended', confirmedAt: 1720000000000 }
      a.terminalSlots = [slot]
      b.terminalSlots = [{ ...slot, state: 'idle' }]
      const requests = []
      let closed = false
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onMessage((raw) => requests.push(JSON.parse(raw)))
        ws.onClose(() => (closed = true))
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').click()
      assert.equal(await (await terminalReport(page)).count(), 0)
      await key(page, '关闭会话管理').click()
      await sessionRow('项目 B').click()
      const button = await terminalReport(page)
      await button.filter({ hasText: /前台空闲/ }).waitFor()
      assert.deepEqual(requests, [])
      await button.click()
      for (let i = 0; i < 100 && !requests.length; i++) await page.waitForTimeout(20)
      await key(page, '关闭会话管理').click()
      for (let i = 0; i < 100 && !closed; i++) await page.waitForTimeout(20)
      assert.ok(closed)
      assert.deepEqual(
        requests.map((r) => [r.targetId, r.threadId, r.type]),
        [['west', 'shared', 'inspect']],
      )
      await (await terminalReport(page)).filter({ hasText: /前台空闲/ }).waitFor()
      assert.equal(requests.length, 1)
      assert.equal(await page.getByText(inspectionWarning).count(), 0)
    },
    { terminal: true },
  ))

test('terminal: missing tmux cannot silently replace a remembered terminal with a temporary shell', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a, sessionRow } = ctx
      page.setDefaultTimeout(5000)
      const saved = { slot: 2, instance: 'f'.repeat(32), state: 'idle', confirmedAt: 1720000000000 }
      a.terminalSlots = [saved]
      const opens = []
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onMessage((raw) => {
          if (typeof raw !== 'string') throw new Error('No input expected')
          const frame = JSON.parse(raw)
          if (frame.type !== 'open') return
          opens.push([frame.slot, frame.instance])
          if (frame.instance) ws.send(JSON.stringify({ type: 'error', code: 'unsupported' }))
          else
            ws.send(
              JSON.stringify({
                type: 'ready',
                user: 'fixture',
                host: 'host.invalid',
                port: 22,
                persistent: false,
              }),
            )
        })
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').click()
      await page.getByRole('button', { name: 'SSH 终端', exact: true }).click()
      const panel = page.getByRole('region', { name: 'SSH 终端' })
      await panel.getByText(/未找到 tmux/).waitFor()
      assert.deepEqual(opens, [[2, saved.instance]])
      await panel.getByRole('button', { name: '新建临时终端' }).click()
      await panel
        .getByText(/设备不支持断线保持/)
        .first()
        .waitFor()
      assert.deepEqual(opens, [
        [2, saved.instance],
        [2, undefined],
      ])
      assert.equal(await panel.getByRole('button', { name: '刷新终端状态' }).count(), 0)
    },
    { terminal: true, hasTouch: true, viewport: { width: 375, height: 640 } },
  ))

test('terminal: a late inspection failure stays silent after a newer observation or the last terminal ends', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a, sessionRow, versions, publish } = ctx
      page.setDefaultTimeout(7000)
      const slot = { slot: 1, instance: 'a'.repeat(32), state: 'active', confirmedAt: 1720000000000 }
      a.terminalSlots = [slot]
      const events = new EventEmitter()
      const next = (name) => once(events, name, { signal: AbortSignal.timeout(7000) })
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onMessage((raw) => {
          assert.equal(JSON.parse(raw).type, 'inspect')
          events.emit('inspect', ws)
        })
        ws.onClose(() => events.emit('closed'))
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').click()
      const button = await terminalReport(page)
      for (const state of ['idle', 'ended']) {
        const request = next('inspect')
        await button.click()
        const [ws] = await request
        await button.filter({ hasText: /正在核对终端/ }).waitFor()
        a.terminalSlots = [{ ...slot, state, confirmedAt: a.terminalSlots[0].confirmedAt + 60_000 }]
        versions.east.revision++
        publish()
        // The accessible name tracks the new catalog even while the text says the probe is busy.
        if (state === 'idle') await page.getByRole('button', { name: /刷新终端状态.*前台空闲/ }).waitFor()
        else await button.waitFor({ state: 'detached' })
        const closed = next('closed')
        ws.send(JSON.stringify({ type: 'error', code: 'probe' }))
        await closed
        if (state === 'idle') await button.filter({ hasText: /前台空闲/ }).waitFor()
        else assert.equal(await button.count(), 0)
        assert.equal(await page.getByText(inspectionWarning).count(), 0)
      }
    },
    { terminal: true },
  ))

test('terminal: a newer catalog supersedes a failed inspection and changing targets cancels the pending read', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a, sessionRow, versions, targets, publish } = ctx
      page.setDefaultTimeout(7000)
      const slot = { slot: 1, instance: 'a'.repeat(32), state: 'active', confirmedAt: 1720000000000 }
      a.terminalSlots = [slot]
      let probes = 0
      let cancelled = false
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onMessage((raw) => {
          assert.equal(JSON.parse(raw).type, 'inspect')
          if (++probes === 1) ws.send(JSON.stringify({ type: 'error', code: 'probe' }))
          else ws.onClose(() => (cancelled = true))
        })
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await sessionRow('项目 A').click()
      const button = await terminalReport(page)
      const previous = await button.innerText()
      await button.click()
      await button.filter({ hasText: /状态未知/ }).waitFor()
      await page.getByText(inspectionWarning).waitFor()
      assert.equal(await button.innerText(), previous.replace('运行中', '状态未知'))
      a.terminalSlots = [{ ...slot, state: 'idle', confirmedAt: slot.confirmedAt + 60_000 }]
      versions.east.revision++
      publish()
      await button.filter({ hasText: /前台空闲/ }).waitFor()
      assert.equal(probes, 1)
      await button.click()
      for (let i = 0; i < 100 && probes !== 2; i++) await page.waitForTimeout(20)
      assert.equal(probes, 2)
      targets.find((t) => t.id === 'east').configRevision++
      delete a.terminalSlots
      versions.east.revision++
      publish()
      await button.waitFor({ state: 'detached' })
      for (let i = 0; i < 100 && !cancelled; i++) await page.waitForTimeout(20)
      assert.ok(cancelled)
      assert.equal(await sessionRow('项目 B').locator('.terminal-summary').count(), 0)
    },
    { terminal: true },
  ))

test('terminal: replacing a native account drops its panes even with the same epoch and raw thread ID', () =>
  withWorkspaceFixture(
    async (ctx) => {
      const { page, a, b, sessionRow, versions, preferences, publish } = ctx
      page.setDefaultTimeout(7000)
      const old = { slot: 2, instance: 'b'.repeat(32), state: 'idle', confirmedAt: 1720000000000 }
      const other = { ...old, slot: 3, instance: 'e'.repeat(32) }
      const fresh = { ...old, slot: 1, instance: 'c'.repeat(32), confirmedAt: old.confirmedAt + 60_000 }
      a.terminalSlots = [old]
      b.terminalSlots = [other]
      const requests = []
      const closes = []
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onMessage((raw) => {
          const frame = JSON.parse(raw)
          if (frame.type === 'resize' || frame.type === 'close') return
          assert.equal(frame.type, 'open')
          requests.push([frame.targetId, frame.threadId, frame.slot, frame.instance])
          const selected = frame.targetId === 'west' ? other : frame.instance ? old : fresh
          ws.onClose(() => closes.push(frame.targetId))
          ws.send(
            JSON.stringify({
              type: 'ready',
              slot: selected.slot,
              persistent: true,
              resumed: !!frame.instance,
              inspect: true,
              user: frame.targetId,
              host: 'host.invalid',
              port: 22,
              instances: { [selected.slot]: selected.instance },
            }),
          )
          ws.send(JSON.stringify({ type: 'status', state: selected.state, slots: [selected] }))
        })
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      const panel = page.getByRole('region', { name: 'SSH 终端' })
      async function show(title, slot) {
        await sessionRow(title).locator('.thread-row').click()
        await page.getByText(title + ' 最近消息', { exact: true }).waitFor()
        await page.getByRole('button', { name: 'SSH 终端', exact: true }).click()
        await panel.getByRole('button', { name: '终端 ' + slot, pressed: true }).waitFor()
        await panel.getByLabel('收起终端').click()
      }
      await show('项目 B', other.slot)
      await show('项目 A', old.slot)
      const changed = page.waitForResponse((res) => res.url().endsWith('/targets/east/preferences'))
      delete a.terminalSlots
      preferences.east.scope = 'c'.repeat(64)
      versions.east.preferencesRevision = 1
      publish()
      await (await changed).finished()
      for (let i = 0; i < 100 && !closes.length; i++) await page.waitForTimeout(20)
      assert.deepEqual(closes, ['east'])
      assert.equal(await (await terminalReport(page)).count(), 0)
      await key(page, '关闭会话管理').click()
      await show('项目 A', fresh.slot)
      await show('项目 B', other.slot)
      assert.deepEqual(requests, [
        ['west', 'shared', other.slot, other.instance],
        ['east', 'shared', old.slot, old.instance],
        ['east', 'shared', 0, undefined],
      ])
      assert.deepEqual(closes, ['east'])
    },
    { terminal: true },
  ))
