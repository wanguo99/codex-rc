import assert from 'node:assert/strict'

// Synthetic clipboard only: realistic PNG raster, no live clipboard contents.
const png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMB/6X5xMsAAAAASUVORK5CYII='

async function pasteImage(input, type = 'image/png', tooLarge = false) {
  assert.equal(
    await input.evaluate(
      (element, { png, type, tooLarge }) => {
        const files = new DataTransfer()
        const data = tooLarge ? new Uint8Array(1_000_001) : Uint8Array.from(atob(png), (c) => c.charCodeAt(0))
        files.items.add(new File([data], 'fixture-image', { type }))
        files.items.add('clipboard image metadata', 'text/plain')
        const event = new ClipboardEvent('paste', { clipboardData: files, bubbles: true, cancelable: true })
        // Firefox strips synthetic files from the native ClipboardEvent constructor.
        // Supply the same isolated DataTransfer explicitly to exercise the handler.
        if (!event.clipboardData?.files.length)
          Object.defineProperty(event, 'clipboardData', { value: files })
        return element.dispatchEvent(event)
      },
      { png, type, tooLarge },
    ),
    false,
    'Image paste must intercept the native text/URL fallback',
  )
}

// The workspace must preserve the draft and keep images local until a send.
export async function assertClipboardImageDraft(page) {
  const input = page.getByLabel('会话消息输入')
  const attachment = page.locator('.attachment-preview')
  const thumbnails = attachment.locator('.attachment-thumb')
  const before = await input.inputValue()
  await pasteImage(input, 'image/svg+xml')
  await page.getByText('仅支持不超过 1 MB 的 PNG/JPEG/WebP 图片。', { exact: true }).waitFor()
  assert.equal(await thumbnails.count(), 0)
  await pasteImage(input, 'image/png', true)
  await page.getByText('仅支持不超过 1 MB 的 PNG/JPEG/WebP 图片。', { exact: true }).waitFor()
  assert.equal(await thumbnails.count(), 0)
  await pasteImage(input)
  await page.getByRole('button', { name: '预览图片 1', exact: true }).waitFor()
  assert.equal(await input.inputValue(), before)
  // Also exercise explicit Paste when the browser allows rich clipboard reads.
  await page.evaluate((data) => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        read: async () => [
          {
            types: ['image/png'],
            getType: async () =>
              new Blob([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], { type: 'image/png' }),
          },
        ],
      },
    })
  }, png)
  try {
    await page.getByRole('button', { name: '粘贴文字或图片', exact: true }).click()
    await page.getByRole('button', { name: '预览图片 2', exact: true }).waitFor()
    assert.equal(await input.inputValue(), before)
  } finally {
    await page.evaluate(() => delete navigator.clipboard)
  }
  await pasteImage(input)
  await page.getByText('每条消息最多附带两张图片。', { exact: true }).waitFor()
  assert.equal(await thumbnails.count(), 2)
  await attachment.getByRole('button', { name: '移除', exact: true }).last().click()
  await page.getByRole('button', { name: '预览图片 2', exact: true }).waitFor({ state: 'detached' })
  assert.equal(await thumbnails.count(), 1)
}
