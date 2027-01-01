import { test, assert, component, button, field, active, fixtureDeployment } from './harness.mjs'
import { workbench, phone, tick, gone } from './workbench.mjs'

const text = (name, content = 'ok') => ({ name, mimeType: 'text/plain', buffer: Buffer.from(content) })
const add = (p) => button(p, '添加附件')
const paste = (p) => button(p, '粘贴文字、图片或文件')
const preview = (p) => p.locator('.composer .attachment-thumb')
const files = (p) => p.locator('.composer .attached-file')
const choose = async (p, origin = add(p)) => {
  const [picker] = await Promise.all([p.waitForEvent('filechooser'), origin.click()])
  return picker
}
const ready = async (p, open) => {
  await open()
  await p.locator('.attach-button:enabled').waitFor()
}
async function photo(p, mimeType = 'image/png', color = 'red') {
  const raw = await p.evaluate(
    ([mime, color]) => {
      const c = document.createElement('canvas')
      c.width = 7
      c.height = 9
      const ctx = c.getContext('2d')
      ctx.fillStyle = color
      ctx.fillRect(0, 0, c.width, c.height)
      return c.toDataURL(mime).split(',')[1]
    },
    [mimeType, color],
  )
  return { name: 'photo.' + mimeType.slice(6), mimeType, buffer: Buffer.from(raw, 'base64') }
}

test('choosing and replacing one image keeps its slot, other files and the draft', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    await ready(p, open)
    await input.fill('保留正文')
    const initial = await choose(p)
    // CHECK att-choose
    assert.ok(initial.isMultiple())
    assert.equal(await initial.element().getAttribute('accept'), '')
    const raster = [await photo(p), await photo(p, 'image/webp')]
    await initial.setFiles([...raster, text('甲.txt', '甲'), text('乙.txt', '乙')])
    const strip = p.locator('.composer .attachment-preview')
    await preview(p).nth(1).waitFor()
    await files(p).nth(1).waitFor()
    // CHECK att-format
    assert.deepEqual(
      await strip.locator('small').allTextContents(),
      raster.map(
        ({ mimeType, buffer }) =>
          mimeType.slice(6).toUpperCase() + ' · ' + Math.round(buffer.length / 1024) + ' KB',
      ),
    )
    assert.equal(await initial.element().inputValue(), '')
    assert.equal(await button(p, '预览图片 2').count(), 1)
    const sources = () => strip.locator('img').evaluateAll((nodes) => nodes.map((el) => el.src))
    const original = await sources()
    const replace = button(strip, '替换').first()
    const one = await choose(p, replace)
    // CHECK att-replacer
    assert.ok(!one.isMultiple())
    assert.equal(await one.element().getAttribute('accept'), 'image/png,image/jpeg,image/webp')
    await one.setFiles(text('不是图片.txt'))
    await p.getByText('图片仅支持 PNG、JPEG、WebP。').waitFor()
    assert.deepEqual(await sources(), original)
    await (await choose(p, replace)).setFiles(await photo(p, 'image/jpeg', 'teal'))
    await strip.getByText(/JPEG ·/).waitFor()
    const newer = await sources()
    // CHECK att-replaced
    assert.equal(newer.length, 2)
    assert.ok(newer[0].startsWith('data:image/jpeg;base64,'))
    assert.equal(newer[1], original[1])
    assert.equal(await p.locator('.attachment-error').count(), 0)
    await button(p, '移除文件 甲.txt').click()
    // CHECK att-remove-text
    assert.deepEqual(await files(p).locator('span').allTextContents(), ['乙.txt'])
    await button(strip, '移除').first().click()
    assert.deepEqual(await sources(), [original[1]])
    assert.equal(await button(p, '预览图片 2').count(), 0)
    await button(p, '移除文件 乙.txt').click()
    await button(strip, '移除').click()
    assert.equal(await p.locator('.composer.has-attachments').count(), 0)
    assert.equal(await input.inputValue(), '保留正文')
    assert.equal(commandWrites.length, 0)
  }))

test('choosing nothing and late file events from another thread leave the active editor alone', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    await ready(p, open)
    await input.fill('选择前')
    await (await choose(p)).setFiles([])
    // CHECK att-empty
    assert.equal(await files(p).count(), 0)
    assert.equal(await p.locator('.attachment-error').count(), 0)
    const old = await choose(p)
    await open('项目 B')
    await p.getByText('项目 B 最近消息', { exact: true }).waitFor()
    await input.fill('选择后')
    await old.setFiles(text('旧文件.txt'))
    await tick(p)
    // CHECK att-retired
    assert.equal(await files(p).count(), 0)
    assert.equal(await input.inputValue(), '选择后')
    await open()
    await p.getByText('项目 A 最近消息', { exact: true }).waitFor()
    assert.equal(await files(p).count(), 0)
    assert.equal(await input.inputValue(), '选择前')
    assert.equal(commandWrites.length, 0)
  }))

test('mixed valid and invalid files keep valid entries, latest error and allow individual removal', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    await ready(p, open)
    await (
      await choose(p)
    ).setFiles([text('数据.md', '正文'), text('合成.DOC'), text('合成.log', ' '), text('后续.txt')])
    await p.getByText('请选择非空的 UTF-8 文本文件。').waitFor()
    // CHECK att-partial
    assert.deepEqual(await files(p).locator('span').allTextContents(), ['数据.md', '后续.txt'])
    assert.ok(await p.locator('button.send').isDisabled())
    await input.press('Enter')
    assert.equal(commandWrites.length, 0)
    await button(p, '移除文件 数据.md').click()
    // CHECK att-clear-error
    assert.equal(await p.locator('.attachment-error').count(), 0)
    assert.equal(await files(p).count(), 1)
    await input.fill('合成消息')
    assert.ok(await p.locator('button.send').isEnabled())
    await open('项目 B')
    await p.getByText('项目 B 最近消息', { exact: true }).waitFor()
    assert.equal(await files(p).count(), 0)
    await open()
    await files(p).first().waitFor()
    // CHECK att-return
    assert.equal(await files(p).locator('span').innerText(), '后续.txt')
    assert.equal(commandWrites.length, 0)
  }))

test('paired file and image strips stay usable on a phone when the viewport becomes shorter', () =>
  workbench(async ({ page: p, open, input }) => {
    await ready(p, open)
    const name = '长'.repeat(90) + '.txt'
    await (
      await choose(p)
    ).setFiles([await photo(p), await photo(p, 'image/jpeg'), text(name), text('短.txt')])
    await files(p).nth(1).waitFor()
    const long = files(p).first().locator('span')
    // CHECK att-truncate
    assert.equal(await long.getAttribute('title'), name)
    assert.ok(
      await long.evaluate(
        (el) => getComputedStyle(el).textOverflow === 'ellipsis' && el.scrollWidth > el.clientWidth,
      ),
    )
    await input.fill('草稿\n'.repeat(20))
    await input.focus()
    for (const [width, height] of [
      [390, 500],
      [360, 410],
      [390, 820],
    ]) {
      await p.setViewportSize({ width, height })
      await p.waitForFunction((h) => document.querySelector('.workspace').offsetHeight === h, height)
      await tick(p)
      const dims = await p.locator('.composer.has-attachments').evaluate((el) => {
        const box = (selector) => el.querySelector(selector).getBoundingClientRect()
        const previews = box('.attachment-preview'),
          files = box('.attached-files'),
          editor = box('textarea'),
          send = box('.send')
        return [
          getComputedStyle(el).getPropertyValue('--attachment-reserve').trim(),
          previews.height,
          files.height,
          editor.height,
          send.bottom,
          files.bottom <= editor.top + 1,
        ]
      })
      // CHECK att-mobile
      assert.ok(
        dims[0] === '262px' &&
          dims[1] > 0 &&
          dims[1] <= height * 0.18 + 1 &&
          dims[2] > 0 &&
          dims[3] >= 34 &&
          dims[4] <= height + 1 &&
          dims[5],
        JSON.stringify(dims),
      )
    }
    await button(p, '移除文件 ' + name).tap()
    assert.equal(await files(p).count(), 1)
    await button(p.locator('.composer .attachment-preview'), '移除').first().tap()
    assert.equal(await preview(p).count(), 1)
  }, phone))

test('pending processing locks input actions, competing paste is rejected and replacement results stay scoped', () =>
  workbench(async ({ page: p, input, open, commandWrites }) => {
    await ready(p, open)
    await input.fill('正在编辑')
    await (await choose(p)).setFiles([await photo(p), text('先前.txt')])
    await files(p).first().waitFor()
    await p.evaluate(() => {
      const read = File.prototype.arrayBuffer
      File.prototype.arrayBuffer = async function () {
        if (this.name === '慢.txt') await new Promise((resolve) => (window.finishRead = resolve))
        return read.call(this)
      }
    })
    await (await choose(p)).setFiles(text('慢.txt'))
    await p.getByText('正在处理附件…').waitFor()
    await p.waitForFunction(() => !!window.finishRead)
    // CHECK att-busy
    for (const node of [
      add(p),
      button(p, '更多附件选项'),
      button(p, '移除文件 先前.txt'),
      button(p, '替换'),
      button(p, '移除'),
      p.locator('button.send'),
    ])
      assert.ok(await node.isDisabled())
    assert.ok(await button(p, '预览图片 1').isEnabled())
    const prevented = await input.evaluate((el) => {
      const clipboardData = new DataTransfer()
      clipboardData.items.add(new File(['附加'], '附加.txt'))
      const ev = new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true })
      return !el.dispatchEvent(ev)
    })
    // CHECK att-busy-paste
    assert.ok(prevented)
    await p.getByText('当前暂不能添加附件，请稍后重试。').waitFor()
    await p.evaluate(() => window.finishRead())
    await files(p).nth(1).waitFor()
    assert.deepEqual(await files(p).locator('span').allTextContents(), ['先前.txt', '慢.txt'])
    assert.equal(commandWrites.length, 0)
  }))

test('explicit paste restores focus, prioritizes image types, preserves filenames and ignores metadata', () =>
  workbench(async ({ page: p, input, open, commandWrites }) => {
    await ready(p, open)
    await input.fill('草稿')
    await p.evaluate(async () => {
      const c = document.createElement('canvas')
      c.width = c.height = 10
      const blob = await new Promise((resolve) => c.toBlob(resolve))
      window.chosen = []
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          read: async () => [
            { types: ['text/plain'], getType: async () => new Blob(['元数据'], { type: 'text/plain' }) },
            {
              types: ['text/plain', 'image/webp', 'image/jpeg', 'image/png'],
              getType: async (type) => {
                window.chosen.push(type)
                return blob
              },
            },
            {
              types: ['text/plain'],
              getType: async () => new File(['正文'], '保留.txt', { type: 'text/plain' }),
            },
          ],
        },
      })
    })
    await paste(p).click()
    await preview(p).first().waitFor()
    await files(p).first().waitFor()
    // CHECK att-rich
    assert.deepEqual(await p.evaluate(() => window.chosen), ['image/png'])
    assert.equal(await input.inputValue(), '草稿')
    assert.equal(await files(p).first().locator('span').innerText(), '保留.txt')
    await active(input)
    assert.equal(commandWrites.length, 0)
  }))

test('clipboard results are ignored after an edit or loss of file eligibility', async (t) => {
  const p = await component(t)
  await p.evaluate(async () => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        read: async () =>
          new Promise(
            (resolve) =>
              (window.finish = () => {
                window.finish = null
                resolve([{ types: ['text/plain'], getType: async () => new File(['正文'], 'fixture.txt') }])
              }),
          ),
      },
    })
    await window.mount(
      'ComposerInput.vue',
      {
        modelValue: '初稿',
        templates: [],
        inputHistory: [],
        placeholder: '输入',
        disabled: false,
        canPasteFiles: true,
        canSendTemplate: false,
        'onUpdate:modelValue': (v) => (window.props.modelValue = v),
      },
      {},
      ['pasteFiles'],
    )
  })
  const input = field(p, '会话消息输入')
  for (const mode of ['draft', 'permission']) {
    await paste(p).click()
    await p.waitForFunction(() => !!window.finish)
    if (mode === 'draft') await input.fill('已改动')
    else await p.evaluate(() => (window.props.canPasteFiles = false))
    await p.evaluate(() => window.finish())
    await p
      .getByText(mode === 'draft' ? '草稿已变化，请再次点击粘贴。' : '当前暂不能添加附件，请稍后重试。')
      .waitFor()
    // CHECK att-stale
    assert.deepEqual(await p.evaluate(() => window.calls), [])
    assert.equal(await input.inputValue(), '已改动')
  }
})

test('clipboard type order, items-only fallback, duplicate avoidance and bounded reads', async (t) => {
  const p = await component(t)
  const info = await p.evaluate(async () => {
    const { pastedFiles, readComposerClipboard } = await import('/src/composerClipboard.ts')
    const { configureLimits } = await import('/src/domain/composer.ts')
    configureLimits({ imageCount: 1, fileCount: 1 })
    const entries = []
    const item = (types) => ({
      types,
      getType: async (type) => {
        entries.push(type)
        return new File(['ok'], 'f', { type })
      },
    })
    const read = async () => [
      item([]),
      item(['text/plain', 'image/webp', 'image/jpeg']),
      item(['text/plain', 'image/gif']),
      item(['application/custom', 'text/plain']),
      item(['image/png']),
    ]
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { read } })
    const got = await readComposerClipboard(true)
    const files = got.files
    const items = [
      { kind: 'string' },
      { kind: 'file', getAsFile: () => null },
      { kind: 'file', getAsFile: () => files[0] },
    ]
    const lengths = [pastedFiles(null), pastedFiles({ files, items }), pastedFiles({ items })].map(
      (f) => f.length,
    )
    entries.length = 0
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { read: async () => [item(['application/custom']), item(['image/webp', 'text/plain'])] },
    })
    await readComposerClipboard(true)
    return { order: files.map((f) => f.type), lengths, count: files.length, other: entries }
  })
  // CHECK att-clip-order
  assert.deepEqual(info.order, ['image/jpeg', 'image/gif', 'text/plain'])
  assert.deepEqual(info.other, ['application/custom', 'image/webp'])
  // CHECK att-clip-budget
  assert.equal(info.count, 3)
  // CHECK att-clip-source
  assert.deepEqual(info.lengths, [0, 3, 1])
})

const low = {
  deployment: () =>
    fixtureDeployment({
      messageLimits: { imageCount: 1, fileCount: 1, textFileBytes: 24, projectFileBytes: 2048 },
    }),
}

test('mixed overflow names only the excess originals and includes the actual destination', () =>
  workbench(async ({ page: p, input, open, a, commandWrites }) => {
    await ready(p, open)
    await input.fill('保留文字')
    const filesIn = [text('一个.txt'), text('两个.txt'), await photo(p), await photo(p, 'image/jpeg')]
    await (await choose(p)).setFiles(filesIn)
    const panel = p.getByRole('dialog', { name: '附件超限' })
    await panel.waitFor()
    // CHECK att-overflow
    assert.equal(await panel.locator('code').innerText(), a.cwd)
    assert.deepEqual(await panel.locator('li').allTextContents(), [
      '两个.txt · 文本最多 1 个',
      'photo.jpeg · 图片最多 1 张',
    ])
    assert.equal(await files(p).count(), 1)
    assert.equal(await preview(p).count(), 1)
    await panel.getByText(/同名文件不会覆盖/).waitFor()
    await panel.getByText(/不会自动发送消息/).waitFor()
    const no = button(panel, '取消'),
      yes = button(panel, '上传原文件')
    // CHECK att-focus
    await active(no)
    await p.keyboard.press('Shift+Tab')
    await active(yes)
    await p.keyboard.press('Tab')
    await active(no)
    await p.mouse.click(2, 2)
    await gone(panel)
    // CHECK att-scrim
    assert.equal(await input.inputValue(), '保留文字')
    assert.equal(await files(p).count(), 1)
    assert.equal(await preview(p).count(), 1)
    await (
      await choose(p, button(p.locator('.attachment-preview'), '替换'))
    ).setFiles(await photo(p, 'image/jpeg'))
    await p.locator('.composer .attachment-preview small').getByText(/JPEG/).waitFor()
    // CHECK att-replace-full
    assert.equal(await preview(p).count(), 1)
    assert.equal(commandWrites.length, 0)
  }, low))

test('overflow without a usable working directory or above the project limit gives only an error', () =>
  workbench(
    async ({ page: p, open, commandWrites }) => {
      await ready(p, open)
      const panel = p.getByRole('dialog', { name: '附件超限' })
      await (await choose(p)).setFiles(text('a.txt', 'a'.repeat(30)))
      await p.getByText(/暂时无法上传到工程目录/).waitFor()
      // CHECK att-no-cwd
      assert.equal(await panel.count(), 0)
      await (await choose(p)).setFiles(text('b.txt', 'a'.repeat(2049)))
      await p.getByText('文件超过工程上传上限。').waitFor()
      // CHECK att-oversize
      assert.equal((await panel.count()) + (await files(p).count()), 0)
      await open('项目 B')
      await p.getByText('项目 B 最近消息', { exact: true }).waitFor()
      assert.equal(await p.locator('.attachment-error').count(), 0)
      assert.equal(commandWrites.length, 0)
    },
    low,
    (ctx) => {
      ctx.a.cwd = ''
      ctx.controls.controlStatusOverride = { cwd: '' }
    },
  ))

test('unsupported preparation errors leave the draft intact and clear processing state', () =>
  workbench(async ({ page: p, input, open, commandWrites }) => {
    await ready(p, open)
    await input.fill('受保护草稿')
    await p.evaluate(() => {
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: {
          read: async () => [
            { types: ['image/png'], getType: async () => new Blob(['image'], { type: 'image/png' }) },
          ],
        },
      })
      Object.defineProperty(crypto, 'randomUUID', {
        value: () => {
          throw new Error('synthetic unavailable browser API')
        },
      })
    })
    await paste(p).click()
    await p.getByText('附件读取失败，请重新选择。').waitFor()
    // CHECK att-prepare-failure
    assert.ok(await add(p).isEnabled())
    assert.equal(await input.inputValue(), '受保护草稿')
    assert.equal(await preview(p).count(), 0)
    assert.equal(commandWrites.length, 0)
  }))
