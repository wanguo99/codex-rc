import { assert, button, fixtureDeployment, test } from './harness.mjs'
import { gone, phone, tick, workbench } from './workbench.mjs'

const file = async (p, color) => {
  const data = await p.evaluate((fill) => {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 8
    const ctx = canvas.getContext('2d')
    ctx.fillStyle = fill
    ctx.fillRect(0, 0, 8, 8)
    return canvas.toDataURL('image/png').split(',')[1]
  }, color)
  return { name: '样张.png', mimeType: 'image/png', buffer: Buffer.from(data, 'base64') }
}
const pick = async (p, name, touch = false) => {
  const target = button(p, name)
  const [chooser] = await Promise.all([p.waitForEvent('filechooser'), touch ? target.tap() : target.click()])
  return chooser
}
const start = async (p, open) => {
  await open()
  await p.locator('.attach-button:enabled').waitFor()
}
const thumb = (p) => p.locator('.composer .attachment-thumb img')
const source = async (p) => thumb(p).getAttribute('src')
const text = { name: '文档.txt', mimeType: 'text/plain', buffer: Buffer.from('合成文字') }

test('W16 手机触摸添加和替换，取消、坏图、原图超限时均不破坏原槽位', () =>
  workbench(
    async ({ page: p, open, input, commandWrites }) => {
      await start(p, open)
      const posts = []
      await p.route('**/project-files?*', (r) => {
        posts.push(r.url())
        return r.abort()
      })
      await input.fill('保留原稿')
      const add = await pick(p, '添加附件', true)
      // CHECK mid-att-touch
      assert.ok(add.isMultiple())
      const a = await file(p, 'red')
      const b = await file(p, 'blue')
      await add.setFiles([a, text])
      await button(p, '移除文件 文档.txt').waitFor()
      const before = await source(p)
      const cancel = await pick(p, '替换', true)
      // CHECK mid-att-touch-replace
      assert.equal(cancel.isMultiple(), false)
      assert.equal(await cancel.element().getAttribute('accept'), 'image/png,image/jpeg,image/webp')
      await cancel.setFiles([])
      await tick(p)
      // CHECK mid-att-cancel
      assert.equal(await source(p), before)
      assert.equal(await p.locator('.attachment-error').count(), 0)
      await (await pick(p, '替换', true)).setFiles({ ...b, buffer: Buffer.from('bad') })
      await p.getByText('无法解码图片，请检查文件。').waitFor()
      // CHECK mid-att-broken
      assert.equal(await source(p), before)
      await (
        await pick(p, '替换', true)
      ).setFiles({ ...b, buffer: Buffer.concat([b.buffer, Buffer.alloc(1500)]) })
      const offer = p.getByRole('dialog', { name: '附件超限' })
      await offer.getByText(/原图超过大小限制/).waitFor()
      await button(offer, '取消').tap()
      await gone(offer)
      // CHECK mid-att-overflow
      assert.equal(await source(p), before)
      assert.equal(await p.locator('.attachment-error').count(), 0)
      await (await pick(p, '替换', true)).setFiles(b)
      await p.waitForFunction(
        (src) => document.querySelector('.composer .attachment-thumb img').src !== src,
        before,
      )
      // CHECK mid-att-reselect
      assert.equal(await source(p), 'data:image/png;base64,' + b.buffer.toString('base64'))
      assert.equal(await thumb(p).count(), 1)
      assert.equal(await input.inputValue(), '保留原稿')
      assert.equal(await p.locator('.attached-file span').innerText(), text.name)
      assert.equal(posts.length + commandWrites.length, 0)
    },
    {
      ...phone,
      deployment: () =>
        fixtureDeployment({ messageLimits: { imageSourceBytes: 1024, projectFileBytes: 4096 } }),
    },
  ))

test('W16 附件组合内主按钮不关闭上传选项，收起后的 Escape 也先于聊天停止快捷键', () =>
  workbench(
    async ({ page: p, open, commandWrites }) => {
      await start(p, open)
      await button(p, '■ 停止').waitFor()
      const trigger = button(p, '更多附件选项')
      const project = button(p, '上传到工程目录')
      const add = button(p, '添加附件')
      await trigger.click()
      await project.waitFor()
      await (await pick(p, '添加附件')).setFiles(text)
      await button(p, '移除文件 文档.txt').waitFor()
      // CHECK mid-att-split
      assert.equal(await trigger.getAttribute('aria-expanded'), 'true')
      assert.ok(await project.isVisible())
      await add.press('Escape')
      await gone(project)
      const stop = p.getByRole('dialog', { name: '停止当前任务？' })
      for (const origin of [add, trigger]) {
        await origin.press('Escape')
        await tick(p)
        // CHECK mid-att-escape
        assert.equal(await stop.count(), 0)
        assert.equal(await trigger.getAttribute('aria-expanded'), 'false')
      }
      assert.equal(commandWrites.length, 0)
    },
    {},
    ({ a }) => Object.assign(a, { status: 'active', activeTurnId: 'steady' }),
  ))

test('W16 工程上传在途仍可替换或移除已有附件，上传的原件和进度不被改写', () =>
  workbench(async ({ page: p, open, input, commandWrites }) => {
    await start(p, open)
    await input.fill('保留原稿')
    await (await pick(p, '添加附件')).setFiles([await file(p, 'red'), text])
    await button(p, '移除文件 文档.txt').waitFor()
    const before = await source(p)
    await p.evaluate(() => {
      window.sent = []
      window.XMLHttpRequest = class {
        upload = {}
        open() {}
        setRequestHeader() {}
        send(source) {
          sent.push([source.name, source.size])
          window.pending = this
        }
        abort() {
          this.onabort()
        }
      }
    })
    await button(p, '更多附件选项').click()
    await (
      await pick(p, '上传到工程目录')
    ).setFiles({ name: '拷贝.bin', mimeType: 'application/octet-stream', buffer: Buffer.alloc(8) })
    const progress = p.locator('.project-upload-progress')
    await progress.waitFor()
    assert.ok(await button(p, '添加附件').isDisabled())
    assert.ok(await button(p, '更多附件选项').isDisabled())
    await (await pick(p, '替换')).setFiles(await file(p, 'blue'))
    await p.waitForFunction(
      (src) => document.querySelector('.composer .attachment-thumb img').src !== src,
      before,
    )
    // CHECK mid-att-replace-pending
    assert.ok(await progress.isVisible())
    await button(p, '移除文件 文档.txt').click()
    // CHECK mid-att-remove-file
    assert.equal(await p.locator('.attached-file').count(), 0)
    await button(p, '移除').click()
    // CHECK mid-att-remove-image
    assert.equal(await thumb(p).count(), 0)
    assert.equal(await input.inputValue(), '保留原稿')
    assert.deepEqual(await p.evaluate(() => sent), [['拷贝.bin', 8]])
    assert.ok(await progress.isVisible())
    await button(progress, '取消').click()
    await gone(progress)
    assert.equal(commandWrites.length, 0)
  }))
