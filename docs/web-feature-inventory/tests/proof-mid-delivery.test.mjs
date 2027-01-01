import { active, assert, button, focused, fromProject, test } from './harness.mjs'
import { gone, tick, workbench } from './workbench.mjs'

test('W17 空草稿保留原生回车，无效非空草稿消费回车，附件读取期间不能发送提示词', () =>
  workbench(async ({ page: p, input, open, commandWrites }) => {
    await open()
    await p.locator('.attach-button:enabled').waitFor()
    await input.evaluate((el) => {
      window.enter = []
      el.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter') queueMicrotask(() => enter.push(ev.defaultPrevented))
      })
    })
    await input.press('Enter')
    // CHECK proof-mid-empty-enter
    assert.equal(await input.inputValue(), '\n')
    await input.fill(' \u3000')
    await input.press('Enter')
    // CHECK proof-mid-invalid-enter
    assert.equal(await input.inputValue(), ' \u3000')
    assert.deepEqual(await p.evaluate(() => enter), [false, true])
    assert.equal(commandWrites.length, 0)
    await input.fill('仍在编辑')
    await p.evaluate(() => {
      File.prototype.arrayBuffer = function () {
        return new Promise((resolve) => {
          window.finish = () => resolve(new TextEncoder().encode('合成内容').buffer)
        })
      }
    })
    const [picker] = await Promise.all([p.waitForEvent('filechooser'), button(p, '添加附件').click()])
    await picker.setFiles({ name: 'draft.txt', mimeType: 'text/plain', buffer: Buffer.from('测试') })
    await p.waitForFunction(() => !!window.finish)
    await p.getByText('正在处理附件…').waitFor()
    // CHECK proof-mid-loading-guard
    assert.ok(await p.locator('button.send').isDisabled())
    await input.press('Enter')
    await button(p, '常用提示词').click()
    const choice = p.locator('.template-choice').first()
    assert.equal(await choice.getAttribute('aria-disabled'), 'true')
    await choice.press('Enter')
    assert.ok(await choice.isVisible())
    await button(p, '关闭常用提示词').click()
    await p.evaluate(() => finish())
    await p.locator('.attached-file').waitFor()
    await p.locator('button.send:enabled').waitFor()
    assert.equal(commandWrites.length, 0)
  }))

test('W17 预检与提交两阶段均标忙，等待确认时使用静止标记，未知结果按原编号键盘与点击复查', () =>
  workbench(async ({ page: p, input, open, commandWrites, commandRecords }) => {
    const { onNextMessagePreflight } = await fromProject('tests/workspace/message-preflight.mjs')
    await open()
    await p.emulateMedia({ reducedMotion: 'reduce' })
    await input.fill('明确投递')
    const send = p.locator('button.send')
    await p.locator('button.send:enabled').waitFor()
    const preflight = Promise.withResolvers()
    const post = Promise.withResolvers()
    const messages = '**/targets/east/threads/shared/messages'
    await onNextMessagePreflight(p, async (route) => {
      await preflight.promise
      await route.fallback()
    })
    await p.route(messages, async (route) => {
      const body = route.request().postDataJSON()
      const op = {
        targetId: 'east',
        threadId: 'shared',
        operationId: body.operationId,
        action: 'message',
        state: 'awaiting_confirmation',
        reviewed: false,
        updatedAt: 1,
      }
      commandWrites.push({ action: 'message', body })
      await post.promise
      commandRecords.push(op)
      await route.fulfill({ json: op })
    })
    const bubble = p.locator('.message.user').filter({ hasText: '明确投递' })
    const style = (marker) =>
      marker.evaluate((el) => [getComputedStyle(el).animationName, getComputedStyle(el).borderStyle])
    const check = async () => {
      const marker = bubble.getByRole('status', { name: '发送中', exact: true })
      await marker.waitFor()
      // CHECK proof-mid-sending-state
      assert.equal(await send.getAttribute('aria-busy'), 'true')
      assert.equal(await send.innerText(), '发送中')
      assert.ok(await send.isDisabled())
      assert.equal(await button(p, '核对操作').count(), 0)
      assert.deepEqual(await style(marker), ['none', 'dotted'])
    }
    try {
      await send.click()
      await check()
      assert.equal(commandWrites.length, 0)
      const sent = p.waitForRequest(messages)
      preflight.resolve()
      await sent
      await check()
    } finally {
      preflight.resolve()
      post.resolve()
    }
    const awaiting = bubble.getByRole('status', { name: '已提交，等待确认', exact: true })
    await awaiting.waitFor()
    // CHECK proof-mid-static-wait
    assert.deepEqual(await style(awaiting), ['none', 'dotted'])
    assert.equal(await send.getAttribute('aria-busy'), 'false')
    const record = commandRecords.at(-1)
    record.state = 'unknown'
    const unknown = button(bubble, '发送结果待核对')
    await unknown.waitFor({ timeout: 9000 })
    const path = '**/targets/east/operations/' + record.operationId
    const resolve = async (action, change) => {
      const methods = []
      await p.route(path, async (route) => {
        methods.push(route.request().method())
        Object.assign(record, change)
        await route.fulfill({ json: record })
      })
      try {
        await Promise.all([p.waitForResponse(path), action()])
        return methods
      } finally {
        await p.unroute(path)
      }
    }
    const reviewed = button(bubble, '已核对，发送结果仍未知')
    const first = await resolve(() => unknown.press('Enter'), { reviewed: true })
    await reviewed.waitFor()
    // CHECK proof-mid-lookup-key
    assert.equal(first[0], 'GET')
    assert.equal(await button(p, '重新发送').count(), 0)
    const second = await resolve(() => reviewed.click(), { state: 'confirmed' })
    await gone(reviewed)
    // CHECK proof-mid-lookup-click
    assert.equal(second[0], 'GET')
    assert.equal(commandWrites.length, 1)
    assert.equal(await bubble.locator('.message-delivery').count(), 0)
    assert.ok(await bubble.isVisible())
  }))

test('W17 可见会话在其他编辑区、菜单、选择和遮罩范围内不拦截 Escape，隐藏弹层不影响确认', () =>
  workbench(
    async ({ page: p, input, open, commandWrites }) => {
      await open()
      await p.locator('.composer-stop:enabled').waitFor()
      const box = p.getByRole('dialog', { name: '停止当前任务？' })
      await input.fill('正文')
      for (const type of [
        'interaction-dock-host',
        'select',
        'rail-drawer',
        'menu',
        'dialog',
        'input',
        'textarea',
        'contenteditable',
        '隐藏聊天',
      ]) {
        const handled = await input.evaluate((input, type) => {
          const chat = input.closest('.chat')
          const field = document.createElement(['select', 'input', 'textarea'].includes(type) ? type : 'div')
          const target = ['menu', 'dialog'].includes(type) ? input : field
          if (type === 'menu' || type === 'dialog') field.setAttribute('role', type)
          if (type === 'contenteditable') field.setAttribute('contenteditable', 'true')
          field.className = type
          field.textContent = '模拟可见项'
          chat.append(field)
          const display = chat.style.display
          if (type === '隐藏聊天') chat.style.display = 'none'
          const ev = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })
          const handled = !target.dispatchEvent(ev)
          chat.style.display = display
          field.remove()
          return handled
        }, type)
        await tick(p)
        // CHECK proof-mid-escape-context
        assert.equal(handled, false, type)
        assert.equal(await box.count(), 0, type)
      }
      await p.evaluate(() => {
        const hidden = document.createElement('div')
        hidden.role = 'dialog'
        hidden.textContent = '不可见'
        hidden.style.visibility = 'hidden'
        document.body.append(hidden)
      })
      await input.press('Escape')
      await active(button(box, '取消'))
      await button(box, '取消').press('Enter')
      await gone(box)
      await tick(p)
      // CHECK proof-mid-stop-cancel
      assert.ok(await focused(input))
      assert.equal(await input.inputValue(), '正文')
      assert.equal(commandWrites.length, 0)
    },
    {},
    ({ a }) => Object.assign(a, { status: 'active', activeTurnId: 'original' }),
  ))

test('W17 实时切换代次后不重用原先失败气泡，返回同名会话不再出现重发入口', () =>
  workbench(async ({ page: p, input, open, commandWrites, controls, versions, publish }) => {
    await open()
    await input.fill('旧代次失败消息')
    controls.rejectNext = true
    await p.locator('button.send:enabled').click()
    const failed = button(p, '发送失败')
    await failed.waitFor()
    await p.locator('.attach-button:enabled').waitFor()
    const old = versions.east.epoch
    const refresh = async (epoch) => {
      const response = p.waitForResponse((r) => r.url().includes('/targets/east/threads?') && r.ok(), {
        timeout: 12000,
      })
      versions.east.epoch = epoch
      versions.east.revision++
      versions.east.catalogRevision = (versions.east.catalogRevision ?? 0) + 1
      publish()
      await response
      await open('项目 B')
      await open()
      await p.locator('.attach-button:enabled').waitFor({ timeout: 12000 })
      await p.getByText('项目 A 最近消息', { exact: true }).waitFor()
    }
    await refresh('replacement-east')
    // CHECK proof-mid-drop-epoch
    assert.equal(await failed.count(), 0)
    await refresh(old)
    assert.equal(await failed.count(), 0)
    assert.equal(await p.getByText('旧代次失败消息', { exact: true }).count(), 0)
    assert.equal(commandWrites.length, 1)
  }))
