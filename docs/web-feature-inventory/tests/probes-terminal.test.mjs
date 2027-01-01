import { active, assert, button, test } from './harness.mjs'
import { gone, phone, tick } from './workbench.mjs'
import { instance, managed, send, slot, systemPaste, terminal } from './terminal-fixture.mjs'

test('手机终端用加号补空槽，点按已有槽位不重开连接，不自动聚焦输入框', () =>
  terminal(
    async ({ p, panel, header, openFrames, messages, binary }) => {
      await header.tap()
      const selected = async (n) => {
        await button(panel, '终端 ' + n + ' 管理').tap()
        await panel.getByRole('button', { name: '终端 ' + n, pressed: true, exact: true }).waitFor()
      }
      await selected(1)
      await button(panel, '添加终端').tap()
      await selected(3)
      // CHECK probe-terminal-mobile-add
      assert.deepEqual(
        openFrames().map((f) => f.slot),
        [0, 3],
      )
      assert.equal(await button(panel, '添加终端').count(), 0)
      for (const n of [2, 4]) {
        await button(panel, '终端 ' + n).tap()
        await selected(n)
        await panel.locator('header strong').filter({ hasText: 'tester@host.invalid:22' }).waitFor()
        // CHECK probe-terminal-mobile-remote
        assert.deepEqual([openFrames().at(-1).slot, openFrames().at(-1).instance], [n, instance(n)])
      }
      for (const n of [1, 2, 3, 4]) {
        await button(panel, '系统键盘').tap()
        await active(panel.getByLabel('终端输入', { exact: true }))
        await panel.locator('button.manage').tap()
        await button(panel, '终端 ' + n).tap()
        await selected(n)
        await tick(p)
        // CHECK probe-terminal-mobile-switch
        assert.equal(
          await panel.getByLabel('终端输入', { exact: true }).evaluate((el) => el === document.activeElement),
          false,
        )
        assert.deepEqual(
          openFrames().map((f) => f.slot),
          [0, 3, 2, 4],
        )
      }
      const summary = panel.locator('.inventory summary')
      await summary.tap()
      // CHECK probe-terminal-mobile-inventory-open
      assert.equal(await panel.locator('.inventory-rows > div:visible').count(), 4)
      await summary.tap()
      // CHECK probe-terminal-mobile-inventory-close
      assert.equal(await panel.locator('.inventory-rows > div:visible').count(), 0)
      await button(panel, '刷新终端状态').tap()
      // CHECK probe-terminal-mobile-inspect
      await panel.locator('.inventory summary').filter({ hasText: '运行中' }).waitFor()
      assert.equal(messages.filter((x) => x.type === 'inspect').length, 1)
      assert.equal(openFrames().length, 4)
      assert.deepEqual(binary, [])
    },
    phone,
    (ws, frame) => {
      const numbers = frame.type === 'open' && !frame.slot ? [1, 2, 4] : [1, 2, 3, 4]
      if (frame.type === 'open')
        managed(
          ws,
          frame.slot || 1,
          numbers.map((n) => slot(n)),
        )
      if (frame.type === 'inspect')
        send(ws, {
          type: 'inventory',
          slots: numbers.map((n) => slot(n, n === 4 ? 'active' : 'idle', 1700000000100)),
        })
    },
  ))

test('手机系统粘贴预览点遮罩或点取消均回到面板阅读模式，保持确认偏好且未发送字节', () =>
  terminal(async ({ p, panel, header, binary }) => {
    const saves = []
    p.on('request', (r) => {
      if (r.method() === 'PUT' && r.url().endsWith('/appearance')) saves.push(r.method())
    })
    await header.tap()
    await panel.getByText('tester@host.invalid:22').waitFor()
    const input = panel.getByLabel('终端输入', { exact: true })
    const prompt = panel.getByRole('dialog', { name: '确认粘贴' })
    for (const cancel of ['mask', 'button']) {
      await button(panel, '系统键盘').tap()
      await active(input)
      await systemPaste(input, '第一行\n第二行')
      await prompt.waitFor()
      const option = prompt.getByLabel('不再提示')
      assert.ok(!(await option.isChecked()))
      await option.tap()
      assert.ok(await option.isChecked())
      if (cancel === 'mask') {
        await panel.locator('.paste-backdrop').tap({ position: { x: 3, y: 4 } })
        // CHECK probe-terminal-mobile-paste-mask
        await gone(prompt)
      } else {
        await button(prompt, '取消').tap()
        // CHECK probe-terminal-mobile-paste-button
        await gone(prompt)
      }
      await active(panel)
      assert.equal(await panel.locator('.terminal-keyboard.read').count(), 1)
      assert.equal(await panel.locator('.native-input:focus').count(), 0)
      assert.deepEqual([saves, binary], [[], []])
    }
  }, phone))

test('手机终端把已有一号和三号实例接到本页，已有二号与新增四号分别保留', () =>
  terminal(
    async ({ panel, header, openFrames, binary }) => {
      await header.tap()
      const selected = async (n) => {
        await button(panel, '终端 ' + n + ' 管理').tap()
        await panel.getByRole('button', { name: '终端 ' + n, pressed: true, exact: true }).waitFor()
      }
      await selected(2)
      await button(panel, '添加终端').tap()
      await selected(4)
      for (const n of [1, 3]) {
        await button(panel, '终端 ' + n).tap()
        await selected(n)
        await panel.locator('header strong').filter({ hasText: 'tester@host.invalid:22' }).waitFor()
        // CHECK probe-terminal-mobile-remote-odd
        assert.deepEqual([openFrames().at(-1).slot, openFrames().at(-1).instance], [n, instance(n)])
      }
      assert.deepEqual(
        openFrames().map((f) => f.slot),
        [0, 4, 1, 3],
      )
      assert.deepEqual(binary, [])
    },
    phone,
    (ws, frame) => {
      if (frame.type === 'open') {
        const numbers = frame.slot ? [1, 2, 3, 4] : [1, 2, 3]
        managed(
          ws,
          frame.slot || 2,
          numbers.map((n) => slot(n)),
        )
      }
    },
  ))

test('桌面粘贴确认由浏览器共同点击目标判断，拖出和拖入都按遮罩取消', () =>
  terminal(async ({ p, panel, header, binary }) => {
    await header.click()
    await panel.getByText('tester@host.invalid:22').waitFor()
    const input = panel.locator('.xterm-helper-textarea')
    const overlay = panel.locator('.paste-backdrop')
    const prompt = overlay.getByRole('dialog', { name: '确认粘贴' })
    await systemPaste(input, '行一\n行二')
    await prompt.waitFor()
    await prompt.locator('strong').hover()
    const box = await overlay.boundingBox()
    await p.mouse.down()
    await p.mouse.move(box.x + 4, box.y + 4, { steps: 5 })
    await p.mouse.up()
    // CHECK probe-terminal-drag-to-backdrop
    await gone(prompt)
    assert.deepEqual(binary, [])
    await systemPaste(input, '行三\n行四')
    await prompt.waitFor()
    const sendButton = await button(prompt, '原样发送').boundingBox()
    await p.mouse.move(box.x + 4, box.y + 4)
    await p.mouse.down()
    await p.mouse.move(sendButton.x + sendButton.width / 2, sendButton.y + sendButton.height / 2, {
      steps: 5,
    })
    await p.mouse.up()
    // CHECK probe-terminal-drag-from-backdrop
    await gone(prompt)
    await tick(p)
    assert.deepEqual(binary, [])
  }))
