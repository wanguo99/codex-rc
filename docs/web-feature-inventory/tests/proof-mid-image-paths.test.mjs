import { active, assert, button, focused, component, field, fromProject, mount, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

test('W16 原生 Ctrl+V 交给附件处理器，键盘和菜单派发的含文件事件都拒绝元数据插入', async (t) => {
  const p = await component(t, phone)
  await p.evaluate(async () => {
    window.items = []
    window.events = []
    await window.mount('ComposerInput.vue', {
      modelValue: '原稿',
      templates: [],
      inputHistory: [],
      canPasteFiles: true,
      disabled: false,
      placeholder: '输入',
      canSendTemplate: false,
      onPasteFiles: (files) => items.push(files.map((file) => file.type)),
      'onUpdate:modelValue': (v) => {
        window.props.modelValue = v
      },
    })
    document.addEventListener('paste', (event) => events.push(event.defaultPrevented))
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 4
    canvas.getContext('2d').fillRect(0, 0, 4, 4)
    const blob = await new Promise((resolve) => canvas.toBlob(resolve))
    await navigator.clipboard.write([
      new ClipboardItem({
        'image/png': blob,
        'text/plain': new Blob(['剪贴板说明'], { type: 'text/plain' }),
      }),
    ])
  })
  const input = field(p, '会话消息输入')
  await input.press('Control+v')
  // CHECK proof-mid-native-image
  assert.deepEqual(await p.evaluate(() => [items, events]), [[['image/png']], [true]])
  assert.equal(await input.inputValue(), '原稿')
  // Chromium on Linux has no platform Command+V service or mobile context menu.
  // Deliver the file event that follows each gesture, with explicit synthetic data.
  for (const source of ['键盘', '菜单']) {
    if (source === '键盘') await input.press('Meta+v')
    else await input.dispatchEvent('contextmenu', { pointerType: 'touch', cancelable: true, bubbles: true })
    const result = await input.evaluate((el, origin) => {
      const data = new DataTransfer()
      data.items.add(new File(['文件正文'], origin + '.txt', { type: 'text/plain' }))
      data.items.add('元数据 ' + origin, 'text/plain')
      const prior = items.length
      const e = new ClipboardEvent('paste', { clipboardData: data, cancelable: true, bubbles: true })
      return [el.dispatchEvent(e), items.slice(prior), el.value]
    }, source)
    // CHECK proof-mid-file-event
    assert.deepEqual(result, [false, [['text/plain']], '原稿'])
  }
})

test('W16 横向滚动待发送图片，首次打开才加载大图，触屏退出保持后方位置', async (t) => {
  const p = await component(t, phone)
  const images = await p.evaluate(() => {
    const root = document.getElementById('app')
    root.classList.add('composer')
    root.style.width = '320px'
    const canvas = document.createElement('canvas')
    canvas.width = 320
    canvas.height = 140
    const ctx = canvas.getContext('2d')
    return Array.from({ length: 9 }, (_, i) => {
      ctx.fillStyle = 'rgb(' + 25 * i + ',0,0)'
      ctx.fillRect(0, 0, 320, 140)
      return canvas.toDataURL('image/jpeg')
    })
  })
  await mount(p, 'AttachmentPreview.vue', { images, files: [], disabled: false })
  const strip = p.locator('.attachment-preview')
  const photo = strip.locator('.attachment-thumb img').first()
  const dims = await photo.boundingBox()
  const controls = strip.locator('.attachment-controls').first()
  const label = strip.locator('small').first()
  // CHECK proof-mid-strip-size
  assert.ok(dims.height === 56 && dims.width >= 44 && dims.width <= 60)
  assert.ok((await controls.boundingBox()).y < (await label.boundingBox()).y)
  await strip.hover()
  await p.mouse.wheel(400, 0)
  await p.waitForFunction(() => document.querySelector('.attachment-preview').scrollLeft > 0)
  const position = () => strip.evaluate((el) => el.scrollLeft)
  assert.ok((await position()) > 0)
  const count = () =>
    p.evaluate(
      () =>
        performance.getEntriesByType('resource').filter((e) => e.name.includes('/ImageViewer.vue')).length,
    )
  assert.equal(await count(), 0)
  const origin = button(p, '预览图片 9')
  await origin.scrollIntoViewIfNeeded()
  const before = await position()
  await origin.tap()
  const reader = p.getByRole('dialog', { name: '待发送图片预览' })
  await active(button(reader, '关闭图片预览'))
  // CHECK proof-mid-lazy-photo
  assert.ok((await count()) > 0)
  assert.equal(await reader.locator('img').getAttribute('src'), images.at(-1))
  assert.ok(await reader.evaluate((el) => el.parentElement.parentElement === document.body))
  assert.equal(await reader.evaluate((el) => getComputedStyle(el).userSelect), 'none')
  assert.equal(await reader.evaluate((el) => getComputedStyle(el.parentElement).overscrollBehavior), 'none')
  await reader.locator('header').hover()
  await p.mouse.wheel(200, 200)
  await tick(p)
  // CHECK proof-mid-photo-underlay
  assert.equal(await position(), before)
  await reader.getByRole('region', { name: '图片查看区' }).tap({ position: { x: 5, y: 5 } })
  await gone(reader)
  await tick(p)
  // CHECK proof-mid-photo-return
  assert.ok(await focused(origin))
  assert.equal(await position(), before)
})

test('W16 真实工作台组件收到图片增量后只删除标记行，按当前会话与轮次读取缩略图', () =>
  workbench(
    async ({ page: p, chat, open, controls, commandWrites }) => {
      const { sendLiveFrame } = await fromProject('tests/live-transcript.mjs')
      const reads = []
      const image = await p.evaluate(() => {
        const canvas = document.createElement('canvas')
        canvas.width = canvas.height = 3
        return canvas.toDataURL('image/jpeg')
      })
      await p.route('**/targets/east/threads/shared/items/image-event?*', (r) => {
        reads.push(Object.fromEntries(new URL(r.request().url()).searchParams))
        return r.fulfill({ json: { images: [image], text: '', nextOffset: null, totalLength: 0 } })
      })
      await open()
      await controls.waitForLiveSelection('east', 'shared')
      await chat.locator('.message').first().waitFor()
      const row = {
        type: 'userMessage',
        id: 'image-event',
        imageLines: [1],
        text: '[image]\n[image]\n实时附件\n[image]尾注',
      }
      sendLiveFrame(controls, true, [{ id: 'turn', status: 'inProgress', items: [row] }])
      const bubble = chat.locator('.message.user .bubble').filter({ hasText: '实时附件' })
      const preview = button(bubble, '查看会话图片 1')
      await preview.waitFor()
      // CHECK proof-mid-live-marker
      assert.equal((await bubble.textContent()).trim(), '[image]\n实时附件\n[image]尾注')
      assert.equal(await preview.locator('img').getAttribute('src'), image)
      assert.deepEqual(reads, [{ turnId: 'turn', images: 'true', archived: 'false', offset: '0' }])
      assert.equal(commandWrites.length, 0)
    },
    {},
    ({ a }) => {
      a.status = 'active'
      a.activeTurnId = 'turn'
    },
  ))

test('W16 图片读取扣住原范围，短 429 最多等待两次，取消或身份变化不再读', async (t) => {
  const p = await component(t)
  const results = await p.evaluate(async () => {
    const { bindSessionDevice } = await import('/src/api.ts')
    const { ApiV2Adapter } = await import('/src/adapters/apiV2.ts')
    const adapter = new ApiV2Adapter()
    const scope = { target: 'example', epoch: 'current', threadId: 'demo' }
    const delays = []
    const requests = []
    const original = window.setTimeout
    const results = []
    for (const policy of ['短时', '长时', '无提示', '撤销', '变化', '仅正文']) {
      bindSessionDevice('fixture', true)
      const signal = new AbortController()
      delays.length = 0
      requests.length = 0
      window.fetch = async (path, options) => {
        requests.push([String(path), options.method])
        const headers = policy === '无提示' ? {} : { 'Retry-After': policy === '长时' ? '4' : '1' }
        return new Response(JSON.stringify({ detail: '合成读取槽忙' }), { status: 429, headers })
      }
      window.setTimeout = (callback, ms, ...args) => {
        if (ms < 1000 || ms > 1149) return original(callback, ms, ...args)
        delays.push(ms)
        return original(() => {
          if (policy === '撤销') signal.abort()
          if (policy === '变化') bindSessionDevice('next', true)
          callback()
        }, 0)
      }
      try {
        await adapter.readItemContent(
          scope,
          'turn',
          'row',
          { archived: false, field: policy === '仅正文' ? 'text' : 'images', offset: 0 },
          signal.signal,
        )
        throw Error('模拟忙碌的读取意外成功')
      } catch (error) {
        results.push([
          requests.length,
          delays.length,
          error.status ?? error.name,
          requests.every(([path, method]) => method === 'GET' && path === requests[0][0]),
        ])
      }
    }
    return results
  })
  // CHECK proof-mid-image-retry-budget
  assert.deepEqual(results, [
    [3, 2, 429, true],
    [1, 0, 429, true],
    [1, 0, 429, true],
    [1, 1, 'AbortError', true],
    [1, 1, 409, true],
    [1, 0, 429, true],
  ])
})
