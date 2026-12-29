import assert from 'node:assert/strict'
import test from 'node:test'
import { withWorkspaceFixture } from './fixture.mjs'
import { loginWorkspace } from './login.mjs'

function mobileTerminal(run) {
  return withWorkspaceFixture(
    async (ctx) => {
      const { page } = ctx
      page.setDefaultTimeout(6500)
      const input = []
      const controls = []
      await page.routeWebSocket('**/api/v2/terminal', (ws) => {
        ws.onMessage((data) => {
          if (typeof data !== 'string') return input.push(data.toString())
          const msg = JSON.parse(data)
          controls.push(msg)
          if (msg.type === 'open') {
            ws.send(
              JSON.stringify({
                type: 'ready',
                user: 'fixture',
                host: 'host.invalid',
                port: 22,
                slot: 1,
                cwd: '/fixture/' + 'long-directory/'.repeat(5),
              }),
            )
            ws.send(Buffer.from('fixture ready\r\n'))
          }
        })
      })
      ctx.updateAttention(false, undefined, false)
      await loginWorkspace(ctx)
      await ctx.sessionRow('项目 A').click()
      const open = page.getByRole('button', { name: 'SSH 终端', exact: true })
      await open.tap()
      const panel = page.getByRole('region', { name: 'SSH 终端' })
      await panel.getByText('fixture ready', { exact: false }).first().waitFor()
      const key = (name) => panel.getByRole('button', { name, exact: true })
      const tap = async (...names) => {
        for (const name of names) await key(name).tap()
      }
      const check = async (expected) => {
        for (let i = 0; i < 100 && input.length < expected.length; i++) await page.waitForTimeout(20)
        await page.waitForTimeout(60)
        assert.deepEqual(input.splice(0), expected)
      }
      const native = panel.getByLabel('终端输入', { exact: true })
      const focused = () => native.evaluate((el) => document.activeElement === el)
      await run({ page, panel, key, tap, check, native, focused, controls, open })
      assert.deepEqual(
        controls.filter((m) => m.type !== 'resize').map((m) => m.type),
        ['open'],
      )
    },
    { terminal: true, hasTouch: true, viewport: { width: 375, height: 812 } },
  )
}

test('terminal keyboard: touch keys send exactly once, switching preserves the same PTY', () =>
  mobileTerminal(async ({ panel, key, tap, check, focused, page, open }) => {
    await panel.locator('.screen').tap()
    await tap('Esc', 'Tab', '↑', '↓', '回车')
    assert.equal(await focused(), false)
    await check(['\x1b', '\t', '\x1b[A', '\x1b[B', '\r'])
    await tap('命令键盘', '大写', 'G', 'i', 't', '空格', '-', '/', '.', '退格', '回车')
    await check(['G', 'i', 't', ' ', '-', '/', '.', '\x7f', '\r'])
    assert.equal(await focused(), false)
    await tap('123', '1', '|', '更多符号', '\\', '~', 'ABC', 'Ctrl', 'c', 'x', '更多按键')
    await tap('Alt', 'a', 'b', 'Home', 'End', 'Ctrl+C', '←', '→')
    await check([
      '1',
      '|',
      '\\',
      '~',
      '\x03',
      'x',
      '\x1ba',
      'b',
      '\x1b[H',
      '\x1b[F',
      '\x03',
      '\x1b[D',
      '\x1b[C',
    ])
    assert.equal(await focused(), false)
    await tap('Alt', '更多按键', 'x')
    await check(['x'])
    await tap('Ctrl', '系统键盘')
    assert.equal(await focused(), true)
    await page.keyboard.insertText('ab')
    await tap('命令键盘', '←', 'z')
    assert.equal(await focused(), false)
    await check(['ab', '\x1b[D', 'z'])
    const stale = await key('回车').elementHandle()
    await tap('大写', '收起终端')
    await panel.waitFor({ state: 'hidden' })
    await stale.evaluate((el) => el.click())
    await open.tap()
    await tap('命令键盘', 'a', '收起键盘')
    await check(['a'])
    assert.equal(await focused(), false)
  }))

test('terminal keyboard: typing or switching input discards a late paste and its automatic Enter', () =>
  mobileTerminal(async ({ page, key, tap, check, focused }) => {
    await page.evaluate(() => {
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          readText: () =>
            new Promise((resolve) => {
              window.finishRead = () => resolve('late')
            }),
        },
      })
    })
    const finish = async () => {
      await page.evaluate(() => {
        window.finishRead()
        delete window.finishRead
      })
    }
    await tap('系统键盘', '粘贴')
    assert.ok(await focused())
    await page.keyboard.insertText('a')
    await finish()
    await check(['a'])
    await tap('命令键盘', '粘贴', '系统键盘')
    await finish()
    await check([])
    await tap('粘贴')
    await finish()
    await check(['late', '\r'])
    await page.setViewportSize({ width: 1280, height: 800 })
    await key('终端 1 管理').waitFor({ state: 'hidden' })
    await key('粘贴').click()
    await page.keyboard.type('d')
    await finish()
    await check(['d'])
  }))

test('terminal keyboard: composing text survives mode requests and stale events cannot submit', () =>
  mobileTerminal(async ({ native, tap, check, focused, page }) => {
    await tap('系统键盘')
    await native.evaluate((el) => {
      el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
      el.value = 'pin'
      el.dispatchEvent(new InputEvent('input', { isComposing: true, bubbles: true }))
    })
    await tap('命令键盘', '回车', '收起键盘', '↑', '终端 1 管理')
    assert.ok(await focused())
    await check([])
    await native.evaluate((el) => {
      el.value = '拼'
      el.dispatchEvent(new CompositionEvent('compositionend', { data: '拼', bubbles: true }))
      el.dispatchEvent(new InputEvent('input', { inputType: 'insertFromComposition', bubbles: true }))
      el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }))
      el.dispatchEvent(new InputEvent('beforeinput', { inputType: 'insertParagraph', cancelable: true }))
    })
    await check(['拼'])
    await tap('命令键盘', '123', '系统键盘')
    await page.keyboard.insertText('文')
    await tap('收起键盘')
    assert.equal(await focused(), false)
    await native.evaluate((el) => {
      el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }))
      el.dispatchEvent(
        new InputEvent('beforeinput', { inputType: 'deleteContentBackward', cancelable: true }),
      )
      const paste = new Event('paste', { bubbles: true, cancelable: true })
      Object.defineProperty(paste, 'clipboardData', { value: { getData: () => 'late' } })
      el.dispatchEvent(paste)
    })
    await check(['文'])
  }))

test('terminal keyboard: single-row viewing, narrow screen, landscape and terminal resize', () =>
  mobileTerminal(async ({ page, panel, controls, tap, check, focused }) => {
    const screen = panel.locator('.screen')
    const fit = async () => {
      await page.waitForFunction(() => {
        const pane = document.querySelector('.ssh-terminal')
        return pane.clientWidth <= innerWidth && pane.getBoundingClientRect().height === innerHeight
      })
      const result = await panel.evaluate((el) => ({
        size: [innerWidth, innerHeight, el.clientWidth, el.clientHeight, el.scrollWidth, el.scrollHeight],
        screen: el.querySelector('.screen').clientHeight,
        overflow: el.scrollWidth > el.clientWidth || el.scrollHeight > el.clientHeight,
        clipped: [...el.querySelectorAll('button')]
          .filter((b) => {
            const box = b.getBoundingClientRect()
            return (
              box.width &&
              (box.left < 0 ||
                box.right > innerWidth ||
                box.bottom > innerHeight ||
                b.scrollWidth > b.clientWidth + 1)
            )
          })
          .map((b) => b.textContent),
      }))
      assert.equal(result.overflow, false, JSON.stringify(result))
      assert.deepEqual(result.clipped, [])
      assert.ok(result.screen >= 60, JSON.stringify(result))
      return result.screen
    }
    const initial = await fit()
    assert.equal(await panel.locator('.aux').count(), 1)
    await tap('命令键盘')
    const editing = await fit()
    assert.ok(initial >= editing + 150 && editing > 480)
    await screen.tap()
    assert.equal(await focused(), false)
    await tap('更多按键')
    for (const viewport of [
      { width: 320, height: 540 },
      { width: 740, height: 320 },
    ]) {
      await page.setViewportSize(viewport)
      await fit()
      await tap('123', '更多符号')
      await fit()
      await tap('ABC')
    }
    await tap('终端 1 管理')
    await panel.getByText(/起始目录/).waitFor()
    await tap('终端 1 管理', '系统键盘')
    await fit()
    await tap('收起键盘')
    await fit()
    await check([])
    assert.ok(controls.some((m) => m.type === 'resize' && m.rows < controls[0].rows))
  }))

test('W23-649,659: a retired clipboard success is silent but a denial still has a visible explanation', () =>
  mobileTerminal(async ({ page, tap, check, panel, focused }) => {
    await page.evaluate(() => {
      window.reads = 0
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          readText: () =>
            new Promise((resolve, reject) => {
              window.reads++
              window.settleRead = (denied) =>
                denied ? reject(new Error('fixture denial')) : resolve('fixture')
            }),
        },
      })
    })
    await tap('粘贴', '系统键盘')
    assert.equal(await focused(), true)
    await page.evaluate(() => window.settleRead(false))
    await check([])
    assert.equal(await panel.locator('.notice,.paste').count(), 0)
    await tap('粘贴', '命令键盘')
    assert.equal(await focused(), false)
    await page.evaluate(() => window.settleRead(true))
    const explanation = panel.getByText('剪贴板不可用，请使用系统复制或粘贴。', { exact: true })
    await explanation.waitFor()
    assert.equal(await explanation.isVisible(), true)
    assert.equal(await page.evaluate(() => window.reads), 2)
    await check([])
  }))

test('W23-157–159,665,668–670: native composition shields the candidate and consumes the final text once', () =>
  mobileTerminal(async ({ page, panel, tap, check, native, focused }) => {
    await page.evaluate(() => {
      window.reads = 0
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          readText: async () => {
            window.reads++
            return 'fixture'
          },
        },
      })
    })
    await tap('系统键盘')
    await native.evaluate((el) => {
      el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }))
      el.value = 'ce'
      el.dispatchEvent(new InputEvent('input', { bubbles: true, isComposing: true }))
      const key = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })
      Object.defineProperty(key, 'keyCode', { value: 229 })
      el.dispatchEvent(key)
    })
    await tap('粘贴', '回车', '命令键盘', '收起键盘')
    const consumed = await native.evaluate((el) => {
      const event = new Event('paste', { bubbles: true, cancelable: true })
      Object.defineProperty(event, 'clipboardData', { value: { getData: () => 'fixture' } })
      return !el.dispatchEvent(event)
    })
    assert.equal(consumed, true)
    assert.equal(await focused(), true)
    assert.equal(await native.inputValue(), 'ce')
    assert.equal(await panel.locator('.paste').count(), 0)
    assert.equal(await page.evaluate(() => window.reads), 0)
    await check([])
    await native.evaluate((el) => {
      el.value = '测'
      el.dispatchEvent(new InputEvent('input', { inputType: 'insertFromComposition', bubbles: true }))
      el.dispatchEvent(new CompositionEvent('compositionend', { data: '测', bubbles: true }))
    })
    await check(['测'])
    assert.equal(await native.inputValue(), '')
    assert.equal(await page.evaluate(() => window.reads), 0)
  }))
